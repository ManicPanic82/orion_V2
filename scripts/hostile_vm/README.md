# Running the hostile-repo E2E in a disposable VM

Hostile repositories may only run in a disposable VM (they can hang, flood,
spawn processes or write anywhere the worker can). This folder has a turnkey
**Windows Sandbox** configuration for Windows 10/11 Pro.

## One-time setup (admin + reboot)

```powershell
# Elevated PowerShell:
Enable-WindowsOptionalFeature -Online -FeatureName "Containers-DisposableClientVM" -All
# then reboot
```

Virtualization must be enabled in the firmware (it already is on this machine:
a hypervisor is present).

## Run the drill

```powershell
New-Item -ItemType Directory -Force "$env:TEMP\orion-vm-results" | Out-Null
& "C:\Windows\System32\WindowsSandbox.exe" "F:\WORK_IN_PROGRESS\Orion_V2\scripts\hostile_vm\OrionHostile.wsb"
```

The sandbox mounts the repo **read-only**, copies it to a writable folder,
installs Python, runs `pytest tests/e2e` with `ORION_DISPOSABLE_VM=1`, and
writes the transcript + exit code into `%TEMP%\orion-vm-results\` (the only
writable mount). Everything else is wiped when the sandbox window closes.

## Expected result

- `test_guard_refuses_on_the_host` is skipped inside the VM (the flag is set)
- `test_hanging_repo_is_killed`, `test_flooding_repo_output_is_bounded`,
  `test_spawning_repo_tree_is_cleaned` run and pass
- `hostile-e2e-exit-code.txt` contains `0`

## Alternative: Hyper-V

If you prefer a persistent VM, Hyper-V is also available on Pro: enable the
feature, create a VM with `New-VM`, install Windows from an ISO, copy the repo
in and run `ORION_DISPOSABLE_VM=1 python -m pytest tests/e2e -q`. The sandbox
path above is much less work.
