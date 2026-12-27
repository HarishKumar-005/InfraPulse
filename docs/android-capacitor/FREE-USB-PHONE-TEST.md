# Free Android USB field test

Phase 4 — Week 4 · Windows · Disposable test session

**No Play Console registration, Cloud project, paid hosting, phone certificate installation or public API is required.** This tests the Android app, camera, location, evidence upload and human review. Google verification is disabled. The Android debug package is `com.infrapulse.field.usb`, labelled **InfraPulse USB Test**. It can coexist with the release app.

## First connection

If the installer is already waiting, go directly to the phone instructions. To start a new session later, start Docker Desktop and double-click [Start USB Test.cmd](../../tools/usb-field-test/Start%20USB%20Test.cmd) on this PC. Keep the window open. Wait for “Ready. Waiting for one authorized USB phone.” Only run one session at a time.

The helper waits for **three hours** after building. It installs automatically on the first single authorized physical Android USB connection. Disconnect unrelated phones before starting. Stop the helper if you do not intend to connect this phone. It never changes phone security settings. The server starts after installation and the exercise lasts **two hours** from launch. Keep the PC awake, Docker running and the USB cable attached.

## On your phone

1. Use Android 8 or later with Google Play services. Turn on Location and automatic date and time. Choose a safe stationary place with good satellite reception.
2. Go to Settings → About phone → Build number. On Samsung look under Software information. Tap Build number seven times and unlock the phone if prompted. If Developer options is already enabled, skip this step.
3. Open Settings → Developer options, sometimes under System. Enable USB debugging. Connect the unlocked phone to this computer with a USB data cable. Choose File transfer if the phone only charges.
4. Approve **Allow USB debugging** for your own PC. A one-time approval is sufficient. Confirm installing InfraPulse USB Test if prompted. Wait for the app to open automatically. The first launch includes database setup and can take several minutes. Do not disable Play Protect or device management.
5. On **Test field capture**, enter a new throwaway passphrase of 10–64 characters. Use it only for this exercise. Tap **Place test zone and start** and allow **Precise location → While using the app**. No email or real InfraPulse password is needed.
6. In **My Tasks**, open **01 · Nearby → Upload Evidence**. On the Evidence tab scroll to the first mandatory item and tap **Capture on site → Start capture session**. The **Take Photo** and **Upload Existing Photo** actions belong to the older upload workflow.
7. Allow camera access. Wait for three fresh fixes, aim for ±15 m and use **Take photo**. Review a non-sensitive test scene, then select **Submit evidence**. Repeat for all three required photos and submit the package for inspection.
8. Sign out. Select **Quality Inspector** on the test sign-in screen and use the same temporary passphrase. Open the submitted package to review its images and decide acceptance or rework. These are two test accounts for one tester. They have separate project roles.

[Android USB setup](https://developer.android.com/studio/run/device) · [ADB authorization](https://developer.android.com/studio/command-line/adb)

## What to expect

| Assignment | Intended result |
| --- | --- |
| 01 · Nearby | Dynamic test area around your rounded starting location. A good fix near the starting point should be within the zone. |
| 02 · Static zone | A fixed test boundary in the same area. |
| 03 · Outside zone | Boundary deliberately offset roughly 2.8 km north. Test from the same position. No travel is needed. |

“Review required” and device integrity “Not evaluated” are correct. The capture channel should be Android native. No test response can be presented as a verified Play verdict. This user-selected test area demonstrates the calculations. It does not represent an independently authorized work site.

The USB pilot uses a 60 s location timeout, three fresh samples, 25 m maximum accuracy for confident assessment, 10 s maximum fix age and a five-minute session. If capture times out, retry in a better location with precise access and working Google Play services. If an upload is interrupted, check the receipt before retrying. An expired challenge requires a new capture.

## Finish or recover

* To finish early, double-click [Stop USB Test.cmd](../../tools/usb-field-test/Stop%20USB%20Test.cmd) while the phone is still attached. Wait for the session to stop. Disconnect the cable, turn off USB debugging and optionally uninstall **InfraPulse USB Test**. Do not uninstall your regular InfraPulse app.
* If the waiting window expires, the cable disconnects or setup fails, stop the session and start a fresh one using the launchers above. This starts over with a new database and certificate. A stale installation cannot reach the replacement backend until the rebuilt test APK is installed.
* If the phone only charges, try another data cable and USB port. Check the authorization prompt. Some Windows machines need the [manufacturer USB driver](https://developer.android.com/studio/run/oem-usb). A managed phone can prohibit debugging. Use an authorized test phone.
* The last session directory is identified by `%LOCALAPPDATA%\InfraPulseUSB\current.txt`. Its status.txt records setup stages. A second launcher cannot own the same local session port. The loopback ports 38443 and 38444 must be free. Each launch builds into a new local directory. Old build artifacts can remain there after shutdown.

## Technical scope

The [test harness](../../tools/usb-field-test/run.py) uses the repository virtual environment, Android SDK, JDK 21 and installed frontend dependencies. It assembles a private build copy with a temporary setup screen. Its certificate authority is unique per run, held in the APK for localhost only. The private CA key never leaves process memory. The server private key is encrypted during TLS startup and the temporary file is removed. See [Android network security configuration](https://developer.android.com/privacy-and-security/security-config).

The phone reaches only the local API through ADB reverse. The one-time setup endpoint creates test users and test assignments in the disposable API alone. Keep the PC and phone trusted. The first setup request defines the exercise accounts. There is no real workplace account provisioning. The test accepts a rounded location to position the boundary and the standard uploaded evidence can contain precise location. Use harmless sample images. No Play services attestation requests are made.

The harness creates fresh Docker containers with loopback ports, verifies the new database host, identity, name and PostGIS version and applies the migration only there. PostgreSQL and private S3 data are temporary. Normal stop removes both test containers, including photos and test rows. Forced termination or a PC crash can interrupt cleanup. The running development stack is separate. The test phone retains local app data until expiry, sign-out or uninstall.

The standalone verification command `backend/.venv/Scripts/python.exe -B tools/usb-field-test/verify.py` exercises the isolated HTTPS server with synthetic inputs. Run it when the phone session is stopped. It does not establish physical GPS accuracy, hardware performance or a real Play verdict. For that final check use the [Play pilot guide](PLAY-INTEGRITY-AND-PHYSICAL-DEVICE-PILOT.md).

[Setup screen](../security/field-capture-qa/usb-test.png) · [Evidence tab](../security/field-capture-qa/usb-evidence.png)
