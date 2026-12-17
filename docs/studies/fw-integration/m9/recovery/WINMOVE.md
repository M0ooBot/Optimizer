# C-STORAGE-02 · Windows finalizer capability

Tested on the approved D: exFAT volume through WSL 9p with an exclusively created disposable scratch child and one-byte files. The Linux capability probe successfully called file and directory fsync. On an occupied empty directory, Linux RENAME_NOREPLACE returned EEXIST and preserved the target. On a fresh destination it returned EINVAL and left the destination absent. This rules out the Linux primitive on the measured destination.

The Windows probe called MoveFileExW once per attempt with flags 0. The fresh directory moved and the Windows helper reopened its exact byte. An occupied empty directory returned Win32 183 and preserved the source and target. In all eight concurrent CreateDirectoryW trials, the creator won, the move returned 183, and both the source content and empty target were preserved. The independent fresh trial exercised the move-success branch. [MoveFileExW](https://learn.microsoft.com/en-us/windows/win32/api/winbase/nf-winbase-movefileexw) · [CreateDirectoryW](https://learn.microsoft.com/en-us/windows/win32/api/fileapi/nf-fileapi-createdirectoryw)

A deliberate exit 74 after a successful move emitted no result. WSL still reopened the destination byte, demonstrating that a missing subprocess receipt cannot establish that the move failed. Native completion, canonical visibility, synchronization and verified readback each need their own evidence. The probe removed only its owned disposable fixture.

| Observation | Value |
| --- | --- |
| Windows build | 26300 |
| Windows PowerShell | 5.1.26100.10248 |
| PowerShell executable SHA-256 | 95ce2acbc6cd9d7f4a22759d39a8d40fc2a53ceeecf068ef856849f0d2076961 |
| Observed Windows probe script SHA-256 | 90102d892e03f753beafed67d037689eafbd541b45461f28b0b1e65e7c1ee5ca |
| Fresh native call | 2.389 ms |
| Entire checks helper, including startup, compilation and fixtures | 2.345 s |
| Lost-receipt helper, including startup and fixture | 1.097 s |

These are capability observations on disposable data. Full-payload storage measures, service receipts, installed MCP readback and Plane UI readback are pending. An ambiguous native result stops dispatch and retains the owned stage and possible canonical result until the Windows process and destination are independently reconciled.
