# Windows compatibility investigation

Status: host diagnostics only. No Windows HyperOS boot has been established.

The current upstream installer requires Apple Silicon macOS. Its ARM64 guest, Darwin emulator binary, launchd GUI service, native Objective-C graphics hooks and macOS release manifest are not interchangeable with Windows binaries. Modern Android Emulator x86_64 builds do not support ARM64 guests; WHPX accelerates compatible guest architectures, not ARM CPU translation. Standalone QEMU ARM availability does not establish ranchu kernel, HAL or graphics compatibility.

## Run the read-only host check

From PowerShell at the repository root (Python 3 required):

```powershell
.\Windows-Check.cmd --output windows-host-report.json
```

If the SDK is outside its normal directory, supply --sdk with the full directory path. If an existing local Android emulator is already running, optionally supply --serial emulator-5554 (replace with its real serial from adb devices). The report checks boot completion, guest ABI and installed Google Play Services, Play Store and Google One packages. It does not sign in, inspect accounts, change device identity, change firmware, or establish service eligibility. Review output for local paths before sharing.

Run unit tests:

```powershell
py -3 -m unittest discover -s windows -p 'test_*.py' -v
```

## Acceptance gates for a future native port

1. Identify a compatible ARM64 virtual machine backend with the required virtual hardware.
2. Boot a compatible unmodified reference Android image using that backend before attempting the HyperOS image.
3. Verify boot, display, input, networking, scoped ADB and clean shutdown.
4. Test app installation and normal sign-in only if supported, without weakening service security or changing device identity.

These gates remain open. The diagnostics never claim the guest has booted based on a host accelerator or executable existing.

Sources:
- https://developer.android.com/studio/run/emulator-acceleration
- https://issuetracker.google.com/issues/373790939
- Upstream scripts/common.py, scripts/setup.py, scripts/host_launch.py, scripts/host_color.py, scripts/launch.py and docs/compatibility.md.
