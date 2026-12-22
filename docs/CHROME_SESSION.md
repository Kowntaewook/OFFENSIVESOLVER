# Chrome CTFd session connection

The Chrome bridge lets the local app reuse the `session` cookie from the active CTFd tab. It does not read Chrome's cookie database or ask for the account password. Chrome asks permission for the exact CTFd origin the first time.

## One-time extension setup

1. Start OFFENSIVESOLVER.
2. In Chrome, open `chrome://extensions` and turn on **Developer mode**.
3. Select **Load unpacked** and choose this repository's `chrome-bridge` directory.
4. Pin **OFFENSIVESOLVER CTFd Session Bridge** to the toolbar.

## Connect a signed-in CTFd tab

1. In OFFENSIVESOLVER, open **Integrations**, enter the CTFd URL, and detect the platform.
2. Select **Browser session cookies** and click **Connect Chrome session**.
3. In Chrome, open the same CTFd origin and sign in if needed.
4. Click the bridge icon and then **이 탭 세션 가져오기**. Approve Chrome's permission for that site.
5. The app validates the cookie by loading the visible challenge list and stores the session locally. If it expires, repeat these steps.

The bridge sends only the CTFd `session` cookie to `127.0.0.1:8788`, over loopback. Its one-time import request expires after two minutes and is bound to the exact site origin. Cookie values are not displayed or written to logs.

For `ctf.idktheflag.sh`, the competition-specific policy still blocks autonomous agent runs. Chrome session connection does not change that policy.
