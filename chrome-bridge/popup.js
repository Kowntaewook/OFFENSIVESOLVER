const API = "http://127.0.0.1:8788";
const button = document.getElementById("connect");
const status = document.getElementById("status");

button.addEventListener("click", async () => {
  button.disabled = true;
  status.textContent = "앱 연결 정보를 확인하는 중…";
  try {
    const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
    if (!tab?.url) throw new Error("현재 탭 주소를 확인할 수 없습니다.");
    const tabUrl = new URL(tab.url);
    if (tabUrl.protocol !== "https:") throw new Error("HTTPS CTFd 탭에서 실행해 주세요.");
    const permissionRequest = chrome.permissions.request({ origins: [`${tabUrl.origin}/*`] });

    const pendingResponse = await fetch(`${API}/api/platform/browser-session/pending`);
    if (!pendingResponse.ok) throw new Error("OFFENSIVESOLVER에서 Chrome 세션 가져오기를 먼저 시작해 주세요.");
    const pending = await pendingResponse.json();
    const target = new URL(pending.target_url);
    if (target.origin !== tabUrl.origin) {
      await chrome.permissions.remove({ origins: [`${tabUrl.origin}/*`] });
      throw new Error("현재 탭과 앱에 설정된 대회 주소가 다릅니다.");
    }

    const granted = await permissionRequest;
    if (!granted) throw new Error("이 대회 사이트의 쿠키 읽기 권한이 허용되지 않았습니다.");

    const cookies = await chrome.cookies.getAll({ url: pending.target_url, name: "session" });
    const session = cookies.find((cookie) => cookie.value && cookie.domain.replace(/^\./, "") === target.hostname)
      || cookies.find((cookie) => cookie.value);
    if (!session) throw new Error("이 탭에서 CTFd 로그인 쿠키를 찾지 못했습니다. Chrome에서 먼저 로그인해 주세요.");

    status.textContent = "세션을 앱에서 확인하는 중…";
    const response = await fetch(`${API}/api/platform/browser-session/complete`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ nonce: pending.nonce, origin: tabUrl.origin, session_cookie: session.value }),
    });
    const result = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(result.detail || "세션 연결에 실패했습니다.");
    status.textContent = result.message || "CTFd 세션이 연결되었습니다.";
  } catch (error) {
    status.textContent = error instanceof Error ? error.message : "세션 연결에 실패했습니다.";
  } finally {
    button.disabled = false;
  }
});
