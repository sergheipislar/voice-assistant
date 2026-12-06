# A Windows 11 virtual machine for testing

The Windows adapters (`assistant/adapters/windows/`) can't run on Ubuntu. A Windows 11 virtual machine on the Ubuntu
laptop lets their tests and a dictation by hand run without the Windows work laptop. The final try with Copilot stays
on the work laptop.

It runs on KVM, the virtualization built into Linux, managed by libvirt. VirtualBox needs its own kernel driver
rebuilt for every new kernel, and it clashes with KVM over the processor's virtualization feature.

## What the laptop needs

- A processor with virtualization switched on: `grep -E -c '(vmx|svm)' /proc/cpuinfo` prints more than 0.
- About 8 GB of memory to give the virtual machine, and 40 to 64 GB of free disk.
- The packages, and membership of the groups that may run virtual machines (log out and in afterwards):

  ```bash
  sudo apt install virt-manager libvirt-daemon-system swtpm swtpm-tools ovmf
  sudo usermod -aG libvirt,kvm $USER
  ```

## Create it

1. Download the Windows 11 disk image (ISO) from Microsoft: <https://www.microsoft.com/software-download/windows11>,
   section "Download Windows 11 Disk Image (ISO) for x64 devices". It is free. Windows runs without a product key,
   showing an "activate" watermark, which doesn't matter for testing.
2. The virtual machine runs as the system user `libvirt-qemu`, which can't enter a home folder by default. Let it
   pass through (not read) the home folder, so it reaches the ISO in `~/Downloads`:

   ```bash
   setfacl -m u:libvirt-qemu:x ~
   ```

3. Create it. Secure startup and the security chip (TPM 2.0) are what Windows 11 requires. The SATA disk and the
   `e1000e` network card have drivers in Windows itself, so no driver disk is needed. The disk grows only as it fills.

   ```bash
   virt-install --connect qemu:///system --name windows-11 --osinfo win11 \
     --memory 8192 --vcpus 6 --cpu host-passthrough \
     --boot firmware=efi,firmware.feature0.name=secure-boot,firmware.feature0.enabled=yes,firmware.feature1.name=enrolled-keys,firmware.feature1.enabled=yes \
     --tpm backend.type=emulator,backend.version=2.0,model=tpm-crb \
     --disk size=64,bus=sata,format=qcow2,sparse=yes \
     --cdrom ~/Downloads/<the ISO file> \
     --network network=default,model=e1000e --graphics spice --video qxl --sound ich9 \
     --noautoconsole
   virt-viewer --connect qemu:///system --wait --reconnect windows-11
   ```

4. In the viewer window, press a key at once when it shows "Press any key to boot from CD or DVD", which lasts about
   5 s. If it is missed, the firmware menu shows: choose Boot Manager, then the DVD-ROM entry, and press keys again.
   Keys can also be sent from Ubuntu, for example `virsh -c qemu:///system send-key windows-11 KEY_SPACE`.
5. Install Windows: "I don't have a product key", Windows 11 Pro, the empty disk. At the account screen, Shift+F10
   and `start ms-cxh:localonly` make a local account; its name must differ from the computer's name.

## Prepare Windows

In a PowerShell window opened as administrator inside the virtual machine (this is the test machine, not the work
laptop, so administrator rights are fine here), switch on the remote login and open its port:

```powershell
Add-WindowsCapability -Online -Name OpenSSH.Server~~~~0.0.1.0
Set-Service -Name sshd -StartupType Automatic
Start-Service sshd
New-NetFirewallRule -Name sshd-in -DisplayName 'OpenSSH Server' -Protocol TCP -LocalPort 22 -Action Allow -Profile Any
```

For a login without a password, put the public key of a key made for the virtual machine
(`ssh-keygen -t ed25519 -f ~/.ssh/windows_vm`) into `C:\ProgramData\ssh\administrators_authorized_keys`, readable
only by Administrators and SYSTEM (`icacls <file> /inheritance:r /grant Administrators:F /grant SYSTEM:F`). The
virtual machine's address comes from `virsh -c qemu:///system domifaddr windows-11`.

Then, still in the virtual machine:

- **Copy and paste, and screen resizing:** install the current VirtIO guest tools,
  `virtio-win-guest-tools.exe` from <https://fedorapeople.org/groups/virt/virtio-win/direct-downloads/archive-virtio/>
  (download it on Ubuntu: the site shows Windows PowerShell a "not a bot" page). The older "SPICE guest tools" ship a
  2017 serial driver that Windows 11 refuses under secure startup (error code 52).
- **The Visual C++ runtime**, which the speech libraries need and a fresh Windows lacks:
  `https://aka.ms/vs/17/release/vc_redist.x64.exe /install /quiet /norestart`.
- **No display sleep:** `powercfg /change monitor-timeout-ac 0` and `powercfg /change standby-timeout-ac 0`. The
  desktop tests fail on a switched-off screen.
- **uv and the project**, the same as on the work laptop (`docs/windows-check.md`, steps 2 and 3): install uv, copy
  the project in (below), and run `uv sync --managed-python` in its folder. `uv run voice-assistant setup
  --no-autostart` downloads the speech model, needed only for a dictation by hand.

## Copy the work in

The branch under test is usually not pushed. From the project folder on Ubuntu, pack the last commit and unpack it
in the virtual machine (Windows has `tar`):

```bash
git archive --format=tar -o /tmp/branch.tar HEAD
scp -i ~/.ssh/windows_vm /tmp/branch.tar <windows user>@<address>:branch.tar
ssh -i ~/.ssh/windows_vm <windows user>@<address> "tar -xf branch.tar -C voice-assistant"
```

Changed files that aren't committed yet are copied one by one with `scp` into the same places. Files deleted on
Ubuntu stay on the virtual machine until removed there.

## Run the tests

Over the remote login, the tests that need no desktop run with `uv run pytest -rs`. The keyboard hook, typing into
windows and the pop-up only work inside the desktop session of the user logged in on the virtual machine's own
screen, so those are skipped there, each listed with the reason "needs the desktop session of the user on the
screen".

To run every test, log in on the virtual machine's screen and run `uv run pytest -rs` in a PowerShell window there.
From Ubuntu, the same can be started in that session with a scheduled task that runs only while the user is logged
on (`schtasks /create ... /it /rl limited`, then `schtasks /run`), writing its output to a file. Don't touch the
virtual machine while they run: the tests press keys and paste.

The remote login runs with administrator rights. A pytest temporary folder it creates
(`%LOCALAPPDATA%\Temp\pytest-of-<user>`) is then closed to the desktop session's ordinary user; delete it before a
desktop run.

## Dictate by hand

The viewer window passes Ubuntu's selected microphone to the virtual machine's sound card ("Line In"). Check it in
`mmsys.cpl`, tab Recording: the green bars move as you speak. If they barely move, raise the input volume in Ubuntu's
sound settings. Stop the Ubuntu copy of the program first (`systemctl --user stop voice-assistant`), or both copies
react to the recording key. Then run `uv run voice-assistant` in the virtual machine's own Terminal.
