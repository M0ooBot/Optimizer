param(
    [Parameter(Mandatory = $true)][string]$Root,
    [ValidateSet('checks', 'lost-receipt')][string]$Scenario = 'checks'
)
$ErrorActionPreference = 'Stop'

function Check([bool]$Condition, [string]$Message) {
    if (-not $Condition) { throw $Message }
}

$full = [IO.Path]::GetFullPath($Root)
Check ($Root -ceq $full -and [IO.Path]::GetPathRoot($full) -ceq 'D:\' -and
    [IO.Path]::GetFileName($full) -cmatch '^\.fw-m9-winmove-[a-f0-9]{32}$') 'Invalid disposable probe directory'
$parent = [IO.Directory]::GetParent($full)
for ($folder = [IO.DirectoryInfo]$full; $null -ne $folder; $folder = $folder.Parent) {
    Check ($folder.Exists -and ($folder.Attributes -band [IO.FileAttributes]::ReparsePoint) -eq 0) 'Unsafe probe ancestor'
}
$marker = Join-Path $parent.FullName '.fw-m9-public-storage-replay'
$markerInfo = Get-Item -LiteralPath $marker -Force
$markerText = "fw-m9-public-storage-replay-v1" + [char]10
Check (-not $markerInfo.PSIsContainer -and
    ($markerInfo.Attributes -band [IO.FileAttributes]::ReparsePoint) -eq 0 -and
    $markerInfo.Length -eq $markerText.Length) 'Invalid scratch marker'
Check ([IO.File]::ReadAllText($marker) -ceq $markerText) 'Wrong scratch marker'
Check ((Get-Volume -DriveLetter D).FileSystem -eq 'exFAT') 'D volume must be exFAT'

Add-Type -TypeDefinition @"
using System;
using System.Runtime.InteropServices;
using System.Threading;
using System.Threading.Tasks;

public static class PublicStorageProbe {
    [DllImport("kernel32.dll", CharSet=CharSet.Unicode, ExactSpelling=true, SetLastError=true)]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool MoveFileExW(string source, string target, uint flags);
    [DllImport("kernel32.dll", CharSet=CharSet.Unicode, ExactSpelling=true, SetLastError=true)]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool CreateDirectoryW(string target, IntPtr attributes);

    public static int Move(string source, string target) {
        return MoveFileExW(source, target, 0) ? 0 : Marshal.GetLastWin32Error();
    }

    public static int[] Race(string source, string target) {
        using (var ready = new ManualResetEventSlim(false))
        using (var start = new ManualResetEventSlim(false)) {
            var creator = Task.Run(() => {
                ready.Set();
                start.Wait();
                return CreateDirectoryW(target, IntPtr.Zero) ? 0 : Marshal.GetLastWin32Error();
            });
            ready.Wait();
            start.Set();
            int move = Move(source, target);
            return new [] { move, creator.GetAwaiter().GetResult() };
        }
    }
}
"@

function ProbePath([string]$Name) {
    Check ($Name -cmatch '^[a-z0-9-]+$') 'Invalid fixture name'
    Join-Path $full $Name
}

function NewSource([string]$Name) {
    $path = ProbePath $Name
    Check (-not (Test-Path -LiteralPath $path)) 'Fixture already exists'
    $null = [IO.Directory]::CreateDirectory($path)
    [IO.File]::WriteAllBytes((Join-Path $path 'payload'), [byte[]]@(120))
    return $path
}

function ExactSource([string]$Path) {
    $item = Join-Path $Path 'payload'
    if (-not [IO.File]::Exists($item)) { return $false }
    $bytes = [IO.File]::ReadAllBytes($item)
    return $bytes.Length -eq 1 -and $bytes[0] -eq 120 -and [IO.Directory]::GetFileSystemEntries($Path).Length -eq 1
}

if ($Scenario -eq 'lost-receipt') {
    $source = NewSource 'lost-source'
    $target = ProbePath 'lost-target'
    Check (-not (Test-Path -LiteralPath $target)) 'Lost-receipt target already exists'
    Check ([PublicStorageProbe]::Move($source, $target) -eq 0) 'Lost-receipt move failed'
    exit 74
}

Check ([IO.Directory]::GetFileSystemEntries($full).Length -eq 0) 'Probe requires an empty disposable root'
$occupiedSource = NewSource 'occupied-source'
$occupiedTarget = ProbePath 'occupied-target'
$null = [IO.Directory]::CreateDirectory($occupiedTarget)
$occupiedError = [PublicStorageProbe]::Move($occupiedSource, $occupiedTarget)
$occupiedPreserved = (ExactSource $occupiedSource) -and [IO.Directory]::Exists($occupiedTarget) -and
    [IO.Directory]::GetFileSystemEntries($occupiedTarget).Length -eq 0
$freshSource = NewSource 'fresh-source'
$freshTarget = ProbePath 'fresh-target'
$moveClock = [Diagnostics.Stopwatch]::StartNew()
$freshError = [PublicStorageProbe]::Move($freshSource, $freshTarget)
$moveClock.Stop()
$freshExact = (ExactSource $freshTarget) -and -not [IO.Directory]::Exists($freshSource)
$race = @()
foreach ($number in 1..8) {
    $source = NewSource "race-source-$number"
    $target = ProbePath "race-target-$number"
    $result = [PublicStorageProbe]::Race($source, $target)
    $valid = if ($result[0] -eq 0) {
        $result[1] -in 80, 183 -and (ExactSource $target) -and -not [IO.Directory]::Exists($source)
    } else {
        $result[0] -in 80, 183 -and $result[1] -eq 0 -and (ExactSource $source) -and
            [IO.Directory]::GetFileSystemEntries($target).Length -eq 0
    }
    $race += [ordered]@{ move_error = $result[0]; create_error = $result[1]; invariant = $valid }
}
[ordered]@{
    occupied_error = $occupiedError; occupied_preserved = $occupiedPreserved
    fresh_error = $freshError; fresh_exact = $freshExact
    fresh_move_ticks = $moveClock.ElapsedTicks; stopwatch_frequency = [Diagnostics.Stopwatch]::Frequency
    races = $race; windows_build = [Environment]::OSVersion.Version.Build
    powershell_version = $PSVersionTable.PSVersion.ToString()
} | ConvertTo-Json -Compress -Depth 4
