DualHealth is free, and it isn't signed with paid Apple or Microsoft certificates yet. So macOS and Windows ask once
before they open it. Nothing in it is harmful, and the [code is public](../../tree/main) to check. The steps below are
the way through.

## Install on Windows

1. Download **DualHealth-setup.exe** below.
2. Open it. If Windows shows **"Windows protected your PC"**, choose **More info ▸ Run anyway**.
3. Press **Install**. No administrator rights are needed.
4. Connect your DualSense (USB cable or Bluetooth) and open **DualHealth** from the Start menu.

**Microsoft Defender (or another antivirus) flagged or removed it?** That is a false positive: unsigned apps made with
PyInstaller are often distrusted. The file is safe. Check its SHA-256 against **SHA256.txt** below (see *Check your
download*). If it matches, open **Windows Security ▸ Virus & threat protection ▸ Protection history**, choose the item,
then **Actions ▸ Allow on device** (or **Restore**). If it keeps being flagged, report the false positive to
Microsoft: https://www.microsoft.com/wdsi/filesubmission

Already installed? This installer updates it in place. Your history, settings and calibrations are kept.

## Install on a Mac

1. Download **DualHealth-mac.dmg** below. It is for Macs with Apple silicon (M1 and later).
2. Open it and drag **DualHealth** onto **Applications**. Eject the disk image, then open **DualHealth** from
   **Applications**.
3. macOS says it can't check the app for malware. Press **Done** (not *Move to Bin*).
4. Open **System Settings ▸ Privacy & Security** and scroll down to **Security**. Next to *"DualHealth" was blocked to
   protect your Mac*, press **Open Anyway**. (The button follows your Mac's language: in some languages it is just
   **Open**.)
5. Confirm with your password or Touch ID, then press **Open**. After that it opens like any app.

You have to try to open the app once (step 2) before step 4: that is what makes **Open Anyway** appear. On macOS 14 the
older way also works: right-click DualHealth ▸ **Open** ▸ **Open**. On macOS 15 and later (including 26 and 27) it does not
for an app that isn't notarised.

Open it from **Applications**, not from the disk image: from the image macOS runs a temporary copy that starts slowly and
can't start with your Mac. DualHealth notices, and offers to show you the Applications folder to drag it across.

## Check your download

Compute the SHA-256 of the file you downloaded and compare it with the one in the checksum file below. If they are the
same (capital or small letters don't matter), it is the file published here. If not, don't open it.

- Windows: `certutil -hashfile DualHealth-setup.exe SHA256`, compared with **SHA256.txt**
- Mac: `shasum -a 256 ~/Downloads/DualHealth-mac.dmg`, compared with **SHA256-mac.txt**

The only official downloads are on this Releases page.

## DualHealth Lite

The same features without the 3D controller (and so without the Overview page): lighter and smaller. Download
**DualHealth-Lite-setup.exe** (Windows) or **DualHealth-Lite-mac.dmg** (Mac). Install one edition or the other, not
both. They share your history and settings. The Windows setup asks first, then removes the other edition; on a Mac the
app offers to move the other one to the Bin. Install it the same way as above; its checksums are in
**SHA256-lite.txt** and **SHA256-mac-lite.txt**.

## Files

- **DualHealth-setup.exe**: the installer (the same file as the versioned one, under a fixed name).
- **DualHealth-Lite-setup.exe**: the Lite installer.
- **DualHealth-mac.dmg**, **DualHealth-Lite-mac.dmg**: the Mac disk images (full, Lite).
- **SHA256.txt**, **SHA256-lite.txt**, **SHA256-mac.txt**, **SHA256-mac-lite.txt**: checksums, to verify the downloads.

What's limited or untested is listed in [docs/LIMITATIONS.md](../../blob/main/docs/LIMITATIONS.md).
Found a problem? [Open an issue](../../issues).
