"use client";

import {
  Activity, ArrowDownRight, ArrowRight, ArrowUpRight, Bot, Boxes, Braces,
  Check, CheckCircle2, ChevronDown, ChevronRight, Circle, CircleDot, Clock3,
  Command, Cpu, Download, ExternalLink, FileSearch, Gauge, Globe2,
  FileText, KeyRound, Layers3, ListFilter, LoaderCircle, LockKeyhole, Menu, MessageSquareText,
  Plus, Radio, RefreshCw, Search, Settings2, Shield, Sparkles, SquareTerminal,
  StopCircle, Terminal, Timer, Trophy, Wifi, X,
} from "lucide-react";
import Image from "next/image";
import * as React from "react";
import {
  Sidebar, SidebarContent, SidebarFooter, SidebarGroup, SidebarGroupContent,
  SidebarGroupLabel, SidebarHeader, SidebarInset, SidebarMenu, SidebarMenuButton,
  SidebarMenuItem, SidebarProvider, SidebarSeparator,
  SidebarTrigger,
} from "@/components/ui/sidebar";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";

type ProviderConfig = {
  ctfd_url: string;
  ctfd_auth_mode: "token" | "login";
  models: string[];
  poll_interval_s: number;
  max_concurrent_challenges: number;
  sandbox_image: string;
  auto_submit: boolean;
  has_ctfd_token: boolean;
  has_ctfd_login: boolean;
  has_openai_key: boolean;
  openai_base_url: string;
  ollama_base_url: string;
  has_ollama_key: boolean;
  coordinator_model: string;
  chatgpt_connected: boolean;
  chatgpt_email: string;
  chatgpt_plan_usage_enabled: boolean;
  cyber_access_program: "standard" | "daybreakBlue";
};

type AgentStatus = { findings?: string; status?: string };
type Challenge = {
  name: string;
  category: string;
  value: number;
  solves: number;
  status: "queued" | "solving" | "solved" | "blocked" | "fallback_failed" | "timeout" | "error" | "no_flag" | "open";
  agents: Record<string, AgentStatus>;
  result?: { flag?: string; submit?: string; status?: string; retry_count?: number; fallback_model?: string | null; message?: string; timeout_reason?: string | null; timeout_profile?: string; writeup_path?: string; writeup_status?: string } | null;
};
type EventItem = { ts: number; level: string; message: string };
type AppState = {
  watcher: "watching" | "stopped";
  source: string;
  models_ready: number;
  challenge_count: number;
  solved_count: number;
  queued_count: number;
  active_challenges: number;
  live_agents: number;
  total_cost_usd: number;
  total_tokens: number;
  config: ProviderConfig;
  challenges: Challenge[];
  events: EventItem[];
};
type TraceEvent = { ts: number; type: string; tool?: string; args?: string; result?: string; text?: string; step?: number };
type PageName = "Overview" | "Challenges" | "Agents" | "Providers" | "Activity";
type UiLanguage = "ko" | "en";
type ProviderForm = {
  ctfd_url: string; ctfd_auth_mode: "token" | "login"; ctfd_token: string; ctfd_user: string; ctfd_pass: string;
  openai_api_key: string; openai_base_url: string; ollama_base_url: string; ollama_api_key: string;
  models: string; poll_interval_s: string; max_concurrent_challenges: string; sandbox_image: string;
  auto_submit: boolean; coordinator_model: string; cyber_access_program: "standard" | "daybreakBlue";
};
type ModelOption = { spec: string; provider: string; model: string; name: string; description?: string; default?: boolean; vision?: boolean };

const englishUi: Record<string, string> = {
  "Daybreak + Luna 기본 조합 적용": "Use the Daybreak + Luna defaults",
  "대시보드": "Dashboard", "대회 현황": "Competition overview", "문제": "Challenges", "문제 목록": "Challenge list",
  "에이전트": "Agents", "에이전트와 풀이 기록": "Agents and solve traces", "연동 설정": "Integrations", "활동 기록": "Activity",
  "계정 및 연동 설정": "Account and integrations", "실행 기록": "Run history", "워크스페이스": "Workspace", "시스템": "System", "대회": "Competition",
  "감시 중": "Watching", "대기 중": "Queued", "풀이 중": "Solving", "해결": "Solved", "보안 제한": "Safety blocked", "재시도 실패": "Retry failed", "시간 초과": "Timed out", "오류": "Error", "미해결": "Unsolved", "실행 중": "Running", "중지됨": "Stopped",
  "주의": "Warning", "정보": "Info", "디버그": "Debug", "설정": "Settings", "연결 설정": "Connection settings", "CTFd 연결": "Connect CTFd", "CTFd 연결 안 됨": "CTFd not connected",
  "활성 대회 없음": "No active competition", "로컬 엔진 준비됨": "Local engine ready", "로컬 엔진 오프라인": "Local engine offline", "실시간 감시": "Live watch", "대회 감시 중": "Watching competition", "감시 중지됨": "Watcher stopped",
  "엔진 준비됨": "Engine ready", "엔진 오프라인": "Engine offline", "확인 주기": "Poll interval", "작업자": "Workers", "문제 대기열": "Challenge queue", "전체 문제": "All challenges", "병렬 에이전트": "Parallel agents", "풀이 현황": "Solve status", "실시간": "Live",
  "최초 해결": "First solves", "모델 토큰": "Model tokens", "누적 비용": "Total cost", "승인된 플래그 없음": "No approved flags", "로그 보기": "View log", "활동 기록 없음": "No activity recorded", "에이전트 대기 중": "Agents waiting", "실행 중인 에이전트 없음": "No active agents",
  "풀이 기록": "Solve trace", "첫 도구 호출 대기 중…": "Waiting for the first tool call…", "코디네이터 지시": "Coordinator instruction", "추가 지시를 입력하세요": "Enter an additional instruction", "보내기": "Send", "선택된 풀이 기록 없음": "No solve trace selected", "웹 요청 분석": "Web request analysis", "호출 경로": "Routes", "방식": "Method", "경로": "Path", "매개변수": "Parameters", "호출 수": "Calls",
  "대기열이 비어 있습니다": "The queue is empty", "대기 중인 문제가 없습니다": "No challenges are waiting", "문제명 또는 분야 검색": "Search by challenge or category", "일치하는 문제가 없습니다": "No matching challenges", "불러온 문제가 없습니다": "No challenges loaded", "기록된 활동 없음": "No activity recorded",
  "문제 대기열에 추가": "Add to challenge queue", "롸업 .md": "Writeup .md", "롸업 생성": "Generate writeup", "롸업 생성 실패": "Writeup generation failed", "자동 재시도 종료": "Automatic retries stopped", "승인된 풀이의 Markdown 롸업 생성": "Generate a Markdown writeup for the approved solve",
  "상태": "Status", "해결 수": "Solves", "분야 · 점수": "Category · points", "분야": "Categories", "대기": "Queued",
  "설정 저장": "Save settings", "CTFd 대회": "CTFd competition", "연결됨": "Connected", "설정 필요": "Setup required", "대회 주소": "Competition URL", "CTFd 인증 방식": "CTFd authentication", "계정 로그인": "Account login", "API 토큰": "API token", "CTFd 사용자명 또는 팀명": "CTFd username or team name", "저장된 계정": "Saved account", "사용자명 또는 팀명": "Username or team name", "CTFd 비밀번호": "CTFd password", "저장된 비밀번호": "Saved password", "비밀번호": "Password", "CTFd API 토큰": "CTFd API token", "저장된 토큰": "Saved token", "확인 후 이 기기에 저장": "Stored on this device after verification", "인증 정보 저장됨": "Credentials saved", "인증 정보 필요": "Credentials required", "CTFd 다시 연결": "Reconnect CTFd",
  "모델 병렬 실행": "Parallel model execution", "새로고침": "Refresh", "모델 추가": "Add model", "모델 선택…": "Choose a model…", "ChatGPT 플랜": "ChatGPT plan", "기본 모델": "Default model", "Terra + Luna 기본 조합 적용": "Use the Terra + Luna defaults", "동시 풀이 작업 수": "Concurrent challenge workers", "최대 48개 · 문제마다 선택한 모델 수만큼 샌드박스가 실행됩니다.": "Up to 48 · each challenge runs one sandbox per selected model.", "CTFd 확인 간격": "CTFd poll interval", "초": "sec", "샌드박스 선택": "Sandbox selection", "자동 모드는 문제 유형과 바이너리 아키텍처를 보고 Ghidra/QEMU 이미지를 선택합니다. 이미지는 미리 빌드되어 있어야 합니다.": "Auto mode chooses Ghidra/QEMU images from the challenge type and binary architecture. Images must be built in advance.", "자동 선택": "Automatic", "기본 이미지 고정": "Pin base image", "Ghidra 이미지 고정": "Pin Ghidra image", "QEMU 이미지 고정": "Pin QEMU image", "Ghidra + QEMU 이미지 고정": "Pin Ghidra + QEMU", "ChatGPT 사이버 프로필": "ChatGPT cyber profile", "표준": "Standard", "Daybreak Blue": "Daybreak Blue", "계정에 승인된 접근 프로필을 각 모델 요청에 지정합니다.": "Apply the account's approved access profile to each model request.", "AI 코디네이터 모델": "AI coordinator model", "사용 안 함": "Disabled", "저장됨": "Saved", "후보 플래그 자동 제출": "Auto-submit candidate flags",
  "OAuth 연결": "OAuth connection", "연결 필요": "Connection required", "미연결": "Not connected", "연결 상태 확인": "Check connection", "ChatGPT로 계속하기": "Continue with ChatGPT", "OpenAI 호환 API": "OpenAI-compatible API", "Ollama / 로컬 서버": "Ollama / local server", "API 기본 주소": "API base URL", "API 키": "API key", "저장된 API 키 · 비워 두면 유지": "Saved API key · leave blank to keep it", "모델을 불러오려면 API 키 입력": "Enter an API key to load models", "기본값: ollama": "Default: ollama", "저장 후 연결 확인": "Save and test connection", "브라우저에서 로그인한 뒤 OFFENSIVESOLVER의 ChatGPT 플랜 사용을 승인하세요. 선택한 모델 요청은 ChatGPT 플랜 사용량에 포함되며, 대화 기록 접근 권한은 요청하지 않습니다.": "Sign in in the browser and approve OFFENSIVESOLVER's ChatGPT plan usage. Selected model requests use plan capacity; conversation history is not requested.", "로그인 중…": "Signing in…",
  "기록": "Records", "건": "", "언어 전환": "Switch language", "한국어": "Korean", "영어": "English", "English": "English",
  "CTF 관제실": "CTF operations console", "간격": "interval", "명 실행 중": "running", "점": "pts", "회 해결": "solves", "개 모델": "models", "개 에이전트": "agents", "문제 {count}": "Challenges: {count}", "대기 {count}": "Queued: {count}", "풀이 중 {count} · 에이전트 {agents}": "Solving {count} · Agents {agents}", "해결 {count}": "Solved {count}", "기록 {count}건": "{count} records", "분야 {count}개": "{count} categories", "호출 경로 {count}개": "{count} routes", "에이전트 {count}개": "{count} agents", "{count}개 모델": "{count} models", "{count}명 실행 중": "{count} running", "{count}초 간격": "{count}s interval", "—점": "— pts",
  "모델 목록을 가져오지 못했습니다.": "Could not load the model list.", "Codex 계정에 연결할 수 없습니다.": "Could not connect to the Codex account.", "요청에 실패했습니다.": "The request failed.", "설정을 이 기기의 로컬 저장소에 저장했습니다.": "Settings saved to this device.", "ChatGPT 계정을 연결하지 못했습니다.": "Could not connect the ChatGPT account.", "ChatGPT 계정이 연결되어 있습니다.": "The ChatGPT account is connected.", "브라우저에서 ChatGPT 로그인과 플랜 사용 승인을 완료해 주세요.": "Finish ChatGPT sign-in and approve plan usage in the browser.", "로그인 상태를 확인하지 못했습니다.": "Could not check the sign-in status.", "ChatGPT 플랜 연결 완료 · 계정에서 사용 가능한 모델을 불러왔습니다.": "ChatGPT plan connected · available account models loaded.", "ChatGPT 로그인이 완료되지 않았습니다.": "ChatGPT sign-in was not completed.", "ChatGPT 연결 대기 시간이 초과되었습니다. 다시 시도해 주세요.": "ChatGPT connection timed out. Please try again.", "ChatGPT 계정에서 {count}개 모델을 불러왔습니다.": "Loaded {count} models from the ChatGPT account.",
  "감시 중지": "Stop watch", "감시 시작": "Start watch", "토큰": "tokens", "솔버 시작 중…": "Starting solver…", "활성 에이전트": "Active agents", "도구 호출": "Tool call", "도구 결과": "Tool result", "시간": "Time", "수준": "Level", "내용": "Message", "ChatGPT 연결 확인": "Check ChatGPT connection", "사용 가능한 모델 추가": "Add an available model", "로컬 서버": "local server",
};

function translate(text: string, language: UiLanguage, vars: Record<string, string | number> = {}) {
  let result = language === "en" ? (englishUi[text] || text) : text;
  for (const [key, value] of Object.entries(vars)) result = result.replaceAll(`{${key}}`, String(value));
  return result;
}

const LanguageContext = React.createContext<UiLanguage>("ko");
function useI18n() {
  const language = React.useContext(LanguageContext);
  return { language, t: (text: string, vars?: Record<string, string | number>) => translate(text, language, vars) };
}

const EMPTY_CONFIG: ProviderConfig = {
  ctfd_url: "", ctfd_auth_mode: "login", models: ["codex/gpt-daybreak-blue-latest", "codex/gpt-6-luna"], poll_interval_s: 1.5,
  max_concurrent_challenges: 8, sandbox_image: "auto", auto_submit: true, has_ctfd_token: false,
  has_ctfd_login: false, has_openai_key: false, openai_base_url: "https://api.openai.com/v1",
  ollama_base_url: "http://127.0.0.1:11434/v1", has_ollama_key: false, coordinator_model: "",
  chatgpt_connected: false, chatgpt_email: "", chatgpt_plan_usage_enabled: false, cyber_access_program: "daybreakBlue",
};
const EMPTY_STATE: AppState = {
  watcher: "stopped", source: "not_configured", models_ready: 0, challenge_count: 0,
  solved_count: 0, queued_count: 0, active_challenges: 0, live_agents: 0,
  total_cost_usd: 0, total_tokens: 0, config: EMPTY_CONFIG, challenges: [], events: [],
};

const navItems: { name: PageName; label: string; icon: React.ElementType; hint: string }[] = [
  { name: "Overview", label: "대시보드", icon: Gauge, hint: "대회 현황" },
  { name: "Challenges", label: "문제", icon: Layers3, hint: "문제 목록" },
  { name: "Agents", label: "에이전트", icon: Bot, hint: "에이전트와 풀이 기록" },
];
const pageLabel: Record<PageName, string> = {
  Overview: "대시보드",
  Challenges: "문제",
  Agents: "에이전트",
  Providers: "연동 설정",
  Activity: "활동 기록",
};

function timeLabel(ts: number, language: UiLanguage = "ko") {
  return new Intl.DateTimeFormat(language === "en" ? "en-US" : "ko-KR", { hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false }).format(new Date(ts * 1000));
}
function shortModel(spec: string) {
  const [provider, ...parts] = spec.split("/");
  return `${provider} · ${parts.join("/")}`;
}
function initials(spec: string) {
  const model = spec.split("/").at(-1) || spec;
  return model.replace(/[^a-zA-Z0-9]/g, "").slice(0, 2).toUpperCase();
}
function statusLabel(status: string) {
  return ({ watching: "감시 중", queued: "대기 중", solving: "풀이 중", solved: "해결", blocked: "보안 제한", fallback_failed: "재시도 실패", timeout: "시간 초과", error: "오류", no_flag: "미해결", open: "미해결", running: "실행 중", stopped: "중지됨" } as Record<string, string>)[status] || status;
}

function eventLevelLabel(level: string) {
  return ({ ERROR: "오류", WARNING: "주의", INFO: "정보", DEBUG: "디버그" } as Record<string, string>)[level] || level;
}
function IconMark({ size = 19 }: { size?: number }) {
  return <span className="grid size-8 shrink-0 place-items-center rounded-lg border border-[#4e272a] bg-[#25191c] shadow-[0_5px_22px_rgba(165,28,36,.3)]"><Image src="/brand/fao-mascot-fangs.png" width={size + 6} height={size + 6} alt="" priority className="size-full object-contain p-0.5" /></span>;
}

export default function Home() {
  const [page, setPage] = React.useState<PageName>("Overview");
  const [language, setLanguage] = React.useState<UiLanguage>("ko");
  const [state, setState] = React.useState<AppState | null>(null);
  const [online, setOnline] = React.useState(false);
  const [notice, setNotice] = React.useState<{ text: string; error?: boolean } | null>(null);
  const [busy, setBusy] = React.useState("");
  const [query, setQuery] = React.useState("");
  const [form, setForm] = React.useState<ProviderForm>({
    ctfd_url: "", ctfd_auth_mode: "login", ctfd_token: "", ctfd_user: "", ctfd_pass: "", openai_api_key: "",
    openai_base_url: "https://api.openai.com/v1", ollama_base_url: "http://127.0.0.1:11434/v1",
    ollama_api_key: "ollama", models: "codex/gpt-daybreak-blue-latest\ncodex/gpt-6-luna",
    poll_interval_s: "1.5", max_concurrent_challenges: "8", sandbox_image: "auto", auto_submit: true,
    coordinator_model: "", cyber_access_program: "daybreakBlue",
  });
  const [traceTarget, setTraceTarget] = React.useState<{ challenge: string; model: string } | null>(null);
  const [traceEvents, setTraceEvents] = React.useState<TraceEvent[]>([]);
  const [bumpText, setBumpText] = React.useState("");
  const [selectedChallenge, setSelectedChallenge] = React.useState("");
  const [modelCatalog, setModelCatalog] = React.useState<ModelOption[]>([]);
  const [modelCatalogError, setModelCatalogError] = React.useState("");
  const [modelCatalogLoaded, setModelCatalogLoaded] = React.useState(false);
  const configSignature = React.useRef("");
  const t = React.useCallback((text: string, vars?: Record<string, string | number>) => translate(text, language, vars), [language]);
  const toggleLanguage = React.useCallback(() => {
    const nextLanguage: UiLanguage = language === "ko" ? "en" : "ko";
    setLanguage(nextLanguage);
    window.localStorage.setItem("offensivesolver-language", nextLanguage);
  }, [language]);

  React.useEffect(() => {
    const stored = window.localStorage.getItem("offensivesolver-language");
    if (stored === "ko" || stored === "en") setLanguage(stored);
  }, []);
  React.useEffect(() => {
    window.localStorage.setItem("offensivesolver-language", language);
    document.documentElement.lang = language;
  }, [language]);

  const refresh = React.useCallback(async () => {
    try {
      const response = await fetch("/api/state", { cache: "no-store" });
      if (!response.ok) throw new Error(`Backend returned ${response.status}`);
      const data = (await response.json()) as AppState;
      setState(data);
      setOnline(true);
      const signature = JSON.stringify(data.config);
      if (signature !== configSignature.current) {
        configSignature.current = signature;
        setForm((old) => ({ ...old,
          ctfd_url: data.config.ctfd_url || old.ctfd_url,
          ctfd_auth_mode: data.config.ctfd_auth_mode || old.ctfd_auth_mode,
          openai_base_url: data.config.openai_base_url || old.openai_base_url,
          ollama_base_url: data.config.ollama_base_url || old.ollama_base_url,
          models: data.config.models.join("\n"),
          poll_interval_s: String(data.config.poll_interval_s),
          max_concurrent_challenges: String(data.config.max_concurrent_challenges),
          sandbox_image: data.config.sandbox_image || "auto",
          auto_submit: data.config.auto_submit,
          coordinator_model: data.config.coordinator_model || "",
          cyber_access_program: data.config.cyber_access_program || "daybreakBlue",
        }));
      }
    } catch {
      setOnline(false);
    }
  }, []);

  const loadModelCatalog = React.useCallback(async () => {
    setBusy("load-models");
    setModelCatalogError("");
    try {
      const response = await fetch("/api/models", { cache: "no-store" });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || t("모델 목록을 가져오지 못했습니다."));
      setModelCatalog(data.models || []);
      const liveCodexModels: ModelOption[] = (data.models || []).filter((model: ModelOption) => model.provider === "codex");
      const daybreak = liveCodexModels.find((model) => model.model === "gpt-daybreak-blue-latest");
      const luna = liveCodexModels.find((model) => model.model === "gpt-6-luna");
      if (daybreak && luna) {
        setForm((old) => {
          const current = old.models.split(/\r?\n/).map((model) => model.trim()).filter(Boolean);
          const previousDefaults = [
            ["codex/gpt-5.4", "codex/gpt-5.4-mini"],
            ["codex/gpt-daybreak-blue-latest", "codex/gpt-6.1-terra"],
            ["codex/gpt-6.1-terra", "codex/gpt-6-luna"],
          ];
          return previousDefaults.some((defaults) => current.length === defaults.length && defaults.every((model, index) => current[index] === model))
            ? { ...old, models: [daybreak.spec, luna.spec].join("\n") }
            : old;
        });
      }
      const codexState = data.providers?.codex;
      if (codexState !== "connected") setModelCatalogError(codexState || t("Codex 계정에 연결할 수 없습니다."));
      else setNotice({ text: t("ChatGPT 계정에서 {count}개 모델을 불러왔습니다.", { count: data.models?.filter((model: ModelOption) => model.provider === "codex").length || 0 }) });
    } catch (error) {
      setModelCatalogError(error instanceof Error ? error.message : t("모델 목록을 가져오지 못했습니다."));
    } finally {
      setBusy("");
      setModelCatalogLoaded(true);
    }
  }, [t]);

  React.useEffect(() => {
    let stopped = false;
    const loop = async () => {
      if (stopped) return;
      await refresh();
      window.setTimeout(loop, 1800);
    };
    void loop();
    return () => { stopped = true; };
  }, [refresh]);

  React.useEffect(() => {
    if (page === "Providers" && !modelCatalogLoaded) void loadModelCatalog();
  }, [page, modelCatalogLoaded, loadModelCatalog]);

  React.useEffect(() => {
    if (!notice) return;
    const timer = window.setTimeout(() => setNotice(null), 4200);
    return () => window.clearTimeout(timer);
  }, [notice]);

  React.useEffect(() => {
    if (!traceTarget) return;
    let stopped = false;
    const load = async () => {
      const params = new URLSearchParams({ challenge_name: traceTarget.challenge, model_spec: traceTarget.model });
      try {
        const response = await fetch(`/api/traces?${params.toString()}`, { cache: "no-store" });
        if (response.ok) {
          const data = await response.json();
          if (!stopped) setTraceEvents(data.events || []);
        }
      } catch { /* traces will retry with the next refresh */ }
    };
    void load();
    const timer = window.setInterval(load, 1500);
    return () => { stopped = true; window.clearInterval(timer); };
  }, [traceTarget]);

  const current = state || EMPTY_STATE;
  const config = current.config || EMPTY_CONFIG;
  const isWatching = current.watcher === "watching";

  async function action(path: string, method = "POST", body?: unknown, busyKey = path) {
    setBusy(busyKey);
    try {
      const response = await fetch(path, {
        method,
        headers: body ? { "Content-Type": "application/json" } : undefined,
        body: body ? JSON.stringify(body) : undefined,
      });
      const payload = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(payload.detail || `Request failed (${response.status})`);
      if (payload.challenges) setState(payload as AppState);
      else await refresh();
      if (payload.message || payload.result) setNotice({ text: payload.message || payload.result });
      return payload;
    } catch (error) {
      setNotice({ text: error instanceof Error ? error.message : t("요청에 실패했습니다."), error: true });
      return null;
    } finally {
      setBusy("");
    }
  }

  function configPayload() {
    const payload: Record<string, unknown> = {
      ctfd_url: form.ctfd_url.trim(),
      ctfd_auth_mode: form.ctfd_auth_mode,
      openai_base_url: form.openai_base_url.trim(),
      ollama_base_url: form.ollama_base_url.trim(),
      models: form.models.split(/\r?\n/).map((model) => model.trim()).filter(Boolean),
      poll_interval_s: Number(form.poll_interval_s),
      max_concurrent_challenges: Number(form.max_concurrent_challenges),
      sandbox_image: form.sandbox_image.trim(),
      auto_submit: form.auto_submit,
      coordinator_model: form.coordinator_model.trim(),
      cyber_access_program: form.cyber_access_program,
    };
    if (form.ctfd_token.trim()) payload.ctfd_token = form.ctfd_token.trim();
    if (form.ctfd_user.trim()) payload.ctfd_user = form.ctfd_user.trim();
    if (form.ctfd_pass.trim()) payload.ctfd_pass = form.ctfd_pass;
    if (form.openai_api_key.trim()) payload.openai_api_key = form.openai_api_key.trim();
    if (form.ollama_api_key.trim()) payload.ollama_api_key = form.ollama_api_key.trim();
    return payload;
  }

  async function saveConfig() {
    const result = await action("/api/config", "POST", configPayload(), "save-config");
    if (result) {
      setForm((old) => ({ ...old, ctfd_token: "", ctfd_user: "", ctfd_pass: "", openai_api_key: "" }));
      setNotice({ text: t("설정을 이 기기의 로컬 저장소에 저장했습니다.") });
    }
  }

  async function testCTFd() {
    const connected = await action("/api/ctfd/connect", "POST", configPayload(), "test-ctfd");
    if (connected) setForm((old) => ({ ...old, ctfd_token: "", ctfd_user: "", ctfd_pass: "" }));
  }

  async function toggleWatcher() {
    if (isWatching) await action("/api/watcher/stop", "POST", undefined, "watcher");
    else {
      const saved = await action("/api/config", "POST", configPayload(), "save-config");
      if (saved) await action("/api/watcher/start", "POST", undefined, "watcher");
    }
  }

  async function generateWriteup(challengeName: string) {
    await action(`/api/challenges/${encodeURIComponent(challengeName)}/writeup`, "POST", undefined, `writeup-${challengeName}`);
  }

  async function testProvider(provider: "codex" | "openai" | "ollama") {
    const saved = await action("/api/config", "POST", configPayload(), "save-config");
    if (saved) await action("/api/provider/test", "POST", { provider }, `test-${provider}`);
  }

  async function connectChatGPT() {
    setBusy("connect-codex");
    setModelCatalogError("");
    try {
      const response = await fetch("/api/provider/codex/connect", { method: "POST" });
      const payload = await response.json();
      if (!response.ok) throw new Error(payload.detail || t("ChatGPT 계정을 연결하지 못했습니다."));
      if (payload.status === "connected") {
        setNotice({ text: payload.message || t("ChatGPT 계정이 연결되어 있습니다.") });
        await loadModelCatalog();
        return;
      }
      setNotice({ text: t("브라우저에서 ChatGPT 로그인과 플랜 사용 승인을 완료해 주세요.") });
      for (let attempt = 0; attempt < 180; attempt += 1) {
        await new Promise((resolve) => window.setTimeout(resolve, 2000));
        const statusResponse = await fetch("/api/provider/codex/status", { cache: "no-store" });
        const status = await statusResponse.json();
        if (!statusResponse.ok) throw new Error(status.detail || t("로그인 상태를 확인하지 못했습니다."));
        if (status.status === "connected") {
          await loadModelCatalog();
          setNotice({ text: t("ChatGPT 플랜 연결 완료 · 계정에서 사용 가능한 모델을 불러왔습니다.") });
          return;
        }
        if (status.status === "disconnected") {
          throw new Error(status.message || t("ChatGPT 로그인이 완료되지 않았습니다."));
        }
      }
      throw new Error(t("ChatGPT 연결 대기 시간이 초과되었습니다. 다시 시도해 주세요."));
    } catch (error) {
      setNotice({ text: error instanceof Error ? error.message : t("ChatGPT 계정을 연결하지 못했습니다."), error: true });
    } finally {
      setBusy("");
    }
  }

  const filteredChallenges = current.challenges.filter((item) =>
    `${item.name} ${item.category}`.toLowerCase().includes(query.toLowerCase()),
  );
  const activeChallengeList = current.challenges.filter((item) => item.status === "solving");
  const queueList = current.challenges.filter((item) => item.status === "queued" || item.status === "timeout" || item.status === "error" || item.status === "no_flag" || item.status === "open");
  const allAgents = current.challenges.flatMap((challenge) => Object.entries(challenge.agents).map(([model, agent]) => ({ challenge, model, agent })));
  const watcherConfigured = Boolean(config.ctfd_url && (config.has_ctfd_token || config.has_ctfd_login));
  const onWatcherAction = isWatching || watcherConfigured ? toggleWatcher : () => setPage("Providers");
  const selected = current.challenges.find((item) => item.name === selectedChallenge) || current.challenges[0];

  return (
    <LanguageContext.Provider value={language}>
    <SidebarProvider defaultOpen className="bg-[#111113] text-[#f4f1f2]">
        <Sidebar collapsible="offcanvas" className="z-20 border-[#2a282c] bg-[#171619]">
          <SidebarHeader className="px-4 pb-4 pt-5">
            <div className="flex items-center gap-3 px-1">
              <IconMark size={18} />
              <div className="min-w-0 flex-1">
                <div className="truncate text-[11px] font-extrabold tracking-[.02em]">OFFENSIVESOLVER</div>
                <div className="mt-0.5 text-[10px] font-medium tracking-[.04em] text-[#8f8b92]">{t("CTF 관제실")}</div>
              </div>
              <button onClick={() => setPage("Providers")} title={t("설정")} className="rounded-md p-1.5 text-[#8f8b92] transition hover:bg-[#28262a] hover:text-white"><Settings2 size={15} /></button>
            </div>
          </SidebarHeader>
          <SidebarSeparator className="bg-[#2a282c]" />
          <SidebarContent className="px-2.5 py-4">
            <SidebarGroup className="p-0">
              <SidebarGroupLabel className="px-2 pb-2 text-[10px] font-bold tracking-[.04em] text-[#8d8990]">{t("워크스페이스")}</SidebarGroupLabel>
              <SidebarGroupContent>
                <SidebarMenu className="gap-0.5">
                  {navItems.map(({ name, label, icon: Icon, hint }) => (
                    <SidebarMenuItem key={name}>
                      <SidebarMenuButton
                        isActive={page === name}
                        tooltip={t(hint)}
                        onClick={() => setPage(name)}
                        className="h-9 rounded-md px-2.5 text-[12px] font-semibold text-[#a6a2a7] data-[active=true]:bg-[#332123] data-[active=true]:text-[#ffb2b4] data-[active=false]:!bg-transparent data-[active=false]:!text-[#a6a2a7] hover:bg-[#242226] hover:text-white data-[active=false]:hover:!bg-[#242226] data-[active=false]:hover:!text-white"
                      >
                        <Icon size={15} strokeWidth={1.8} />
                        <span>{t(label)}</span>
                        {name === "Challenges" && current.queued_count > 0 && <span className="ml-auto rounded-full bg-[#a72c32] px-1.5 py-0.5 text-[9px] font-bold text-white">{current.queued_count}</span>}
                        {name === "Agents" && current.live_agents > 0 && <span className="ml-auto flex size-1.5 rounded-full bg-[#f3484e]" />}
                      </SidebarMenuButton>
                    </SidebarMenuItem>
                  ))}
                </SidebarMenu>
              </SidebarGroupContent>
            </SidebarGroup>
            <div className="mx-2 my-4 border-t border-[#2b292d]" />
            <SidebarGroup className="p-0">
              <SidebarGroupLabel className="px-2 pb-2 text-[10px] font-bold tracking-[.04em] text-[#8d8990]">{t("시스템")}</SidebarGroupLabel>
              <SidebarGroupContent>
                <SidebarMenu className="gap-0.5">
                  <SidebarMenuItem>
                    <SidebarMenuButton isActive={page === "Providers"} tooltip={t("계정 및 연동 설정")} onClick={() => setPage("Providers")} className="h-9 rounded-md px-2.5 text-[12px] font-semibold text-[#a6a2a7] data-[active=true]:bg-[#332123] data-[active=true]:text-[#ffb2b4] data-[active=false]:!bg-transparent data-[active=false]:!text-[#a6a2a7] hover:bg-[#242226] hover:text-white data-[active=false]:hover:!bg-[#242226] data-[active=false]:hover:!text-white"><KeyRound size={15} strokeWidth={1.8} /><span>{t("연동 설정")}</span></SidebarMenuButton>
                  </SidebarMenuItem>
                  <SidebarMenuItem>
                    <SidebarMenuButton isActive={page === "Activity"} tooltip={t("실행 기록")} onClick={() => setPage("Activity")} className="h-9 rounded-md px-2.5 text-[12px] font-semibold text-[#a6a2a7] data-[active=true]:bg-[#332123] data-[active=true]:text-[#ffb2b4] data-[active=false]:!bg-transparent data-[active=false]:!text-[#a6a2a7] hover:bg-[#242226] hover:text-white data-[active=false]:hover:!bg-[#242226] data-[active=false]:hover:!text-white"><Activity size={15} strokeWidth={1.8} /><span>{t("활동 기록")}</span></SidebarMenuButton>
                  </SidebarMenuItem>
                </SidebarMenu>
              </SidebarGroupContent>
            </SidebarGroup>
            <SidebarGroup className="mt-4 p-0">
              <SidebarGroupLabel className="px-2 pb-2 text-[10px] font-bold tracking-[.04em] text-[#8d8990]">{t("대회")}</SidebarGroupLabel>
              <SidebarGroupContent>
                <div className="mx-1 rounded-lg border border-[#302d31] bg-[#1b1a1d] p-3">
                  <div className="flex items-center gap-2">
                    <span className={`size-1.5 rounded-full ${isWatching ? "bg-[#ed3c43]" : "bg-[#625f64]"}`} />
                    <span className="text-[11px] font-semibold">{isWatching ? t("감시 중") : t("활성 대회 없음")}</span>
                  </div>
                  <p className="mt-2 truncate text-[10px] text-[#8f8b92]">{config.ctfd_url || t("CTFd 연결 안 됨")}</p>
                  <button onClick={() => setPage("Providers")} className="mt-3 flex items-center gap-1 text-[10px] font-semibold text-[#eb767b] hover:text-[#ffb1b3]">
                    {config.ctfd_url ? t("연결 설정") : t("CTFd 연결")}<ArrowRight size={11} />
                  </button>
                </div>
              </SidebarGroupContent>
            </SidebarGroup>
          </SidebarContent>
          <SidebarFooter className="mt-auto border-t border-[#2a282c] px-3 py-3">
            <div className="flex items-center gap-2 rounded-md px-2 py-1.5">
              <span className={`size-1.5 rounded-full ${online ? "bg-[#7cc59b]" : "bg-[#d44e50]"}`} />
              <span className="text-[10px] text-[#8a868c]">{online ? t("로컬 엔진 준비됨") : t("로컬 엔진 오프라인")}</span>
              <span className="ml-auto font-mono text-[9px] text-[#89858c]">v0.1.0</span>
            </div>
          </SidebarFooter>
        </Sidebar>

        <SidebarInset className="min-h-svh bg-[#111113]">
          <header className="sticky top-0 z-10 flex h-[54px] items-center justify-between border-b border-[#29272b] bg-[#111113]/95 px-4 backdrop-blur md:px-7">
            <div className="flex items-center gap-3">
              <SidebarTrigger className="grid size-8 place-items-center rounded-md border border-[#302d31] bg-[#1b1a1d] text-[#aaa6ab] hover:bg-[#28262a] md:hidden" />
              <div className="hidden items-center gap-2 text-[11px] text-[#8f8b92] sm:flex">
                <span>OFFENSIVESOLVER</span><ChevronRight size={12} /><span className="font-semibold text-[#e9e5e7]">{t(pageLabel[page])}</span>
              </div>
              <div className="flex items-center gap-2 sm:hidden"><IconMark size={15} /></div>
            </div>
            <div className="flex items-center gap-2.5">
              <div className="hidden items-center gap-2 rounded-md border border-[#302d31] bg-[#19181b] px-2.5 py-1.5 sm:flex">
                <span className={`size-1.5 rounded-full ${current.source === "connected" ? "bg-[#71bf94]" : "bg-[#706d72]"}`} />
                <span className="max-w-[180px] truncate text-[10px] text-[#aaa6ab]">{current.source === "connected" ? config.ctfd_url : t("CTFd 연결 안 됨")}</span>
                <button onClick={() => setPage("Providers")} className="ml-1 text-[#8f8b92] hover:text-white"><ChevronDown size={12} /></button>
              </div>
              <div className={`hidden items-center gap-1.5 text-[10px] font-semibold sm:flex ${isWatching ? "text-[#ed6d72]" : "text-[#858187]"}`}>
                <Radio size={13} />{isWatching ? t("실시간 감시") : t("대기 중")}
              </div>
              <button onClick={toggleLanguage} title={t("언어 전환")} aria-label={t("언어 전환")} className="h-8 rounded-md border border-[#302d31] bg-[#1b1a1d] px-2.5 text-[10px] font-bold text-[#c7c2c7] transition hover:border-[#553438] hover:bg-[#282126] hover:text-white">{language === "ko" ? "EN" : "한국어"}</button>
              <Button onClick={onWatcherAction} disabled={!online || busy === "watcher"} size="sm" className={`h-8 min-w-[120px] rounded-md text-[11px] font-bold ${isWatching ? "border border-[#453034] bg-[#211b1e] text-[#f18a8e] hover:bg-[#322326]" : "bg-[#c83037] text-white hover:bg-[#e23b43]"}`}>
                {busy === "watcher" ? <LoaderCircle size={13} className="animate-spin" /> : isWatching ? <><StopCircle size={13} />{t("감시 중지")}</> : watcherConfigured ? <><Radio size={13} />{t("감시 시작")}</> : <><Wifi size={13} />{t("CTFd 연결")}</>}
              </Button>
            </div>
          </header>

          <main className="mx-auto w-full max-w-[1600px] px-4 pb-10 pt-6 md:px-7 md:pt-8">
            {page === "Providers" ? (
              <ProviderView form={form} setForm={setForm} config={config} busy={busy} modelCatalog={modelCatalog} modelCatalogError={modelCatalogError} onLoadModels={loadModelCatalog} onSave={saveConfig} onTestCTFd={testCTFd} onTestProvider={testProvider} onConnectChatGPT={connectChatGPT} />
            ) : page === "Challenges" ? (
              <ChallengeView state={current} query={query} setQuery={setQuery} challenges={filteredChallenges} busy={busy} onQueue={(name) => action("/api/queue", "POST", { challenge_name: name }, `queue-${name}`)} onWriteup={generateWriteup} />
            ) : page === "Agents" ? (
              <AgentsView challenges={activeChallengeList} agents={allAgents} traceTarget={traceTarget} setTraceTarget={setTraceTarget} traces={traceEvents} bumpText={bumpText} setBumpText={setBumpText} busy={busy} onBump={(name, model) => action(`/api/challenges/${encodeURIComponent(name)}/bump`, "POST", { model_spec: model, insights: bumpText }, `bump-${name}`)} />
            ) : page === "Activity" ? (
              <ActivityView events={current.events} />
            ) : (
              <OverviewView state={current} online={online} busy={busy} active={activeChallengeList} queue={queueList} events={current.events} setPage={setPage} onQueue={(name) => action("/api/queue", "POST", { challenge_name: name }, `queue-${name}`)} onWriteup={generateWriteup} />
            )}
          </main>
        </SidebarInset>
      {notice && <div role="status" className={`fixed bottom-5 right-5 z-50 flex max-w-[min(90vw,440px)] items-start gap-2 rounded-lg border px-4 py-3 text-[12px] shadow-2xl ${notice.error ? "border-[#793137] bg-[#271a1d] text-[#ffc7c9]" : "border-[#493034] bg-[#201b1e] text-[#f2d8da]"}`}><span className="mt-0.5">{notice.error ? <X size={14} /> : <Check size={14} />}</span><span>{notice.text}</span></div>}
    </SidebarProvider>
    </LanguageContext.Provider>
  );
}

function SectionHeading({ title, action }: { title: string; action?: React.ReactNode }) {
  return <div className="mb-6 flex flex-wrap items-end justify-between gap-4"><h1 className="text-[24px] font-semibold tracking-[-.035em] text-[#f2eef0] md:text-[27px]">{title}</h1>{action}</div>;
}

function OverviewView({ state, online, busy, active, queue, events, setPage, onQueue, onWriteup }: { state: AppState; online: boolean; busy: string; active: Challenge[]; queue: Challenge[]; events: EventItem[]; setPage: (page: PageName) => void; onQueue: (name: string) => void; onWriteup: (name: string) => void }) {
  const { t, language } = useI18n();
  return <>
    <div className="mb-7 flex flex-wrap items-end justify-between gap-4">
      <div>
        <h1 className="text-[25px] font-semibold tracking-[-.035em] md:text-[29px]">{t("대회 현황")}</h1>
      </div>
      <div className="flex items-center gap-2">
        <Button variant="outline" size="sm" onClick={() => setPage("Providers")} className="h-8 gap-1.5 border-[#343136] bg-[#1a191c] text-[11px] text-[#c7c2c7] hover:bg-[#252327]"><Settings2 size={13} />{t("설정")}</Button>
        <Button variant="outline" size="sm" onClick={() => setPage("Activity")} className="h-8 gap-1.5 border-[#343136] bg-[#1a191c] text-[11px] text-[#c7c2c7] hover:bg-[#252327]"><Activity size={13} />{t("활동 기록")}</Button>
      </div>
    </div>

    <div className="relative mb-5 overflow-hidden rounded-lg border border-[#493034] bg-[linear-gradient(112deg,#26191c_0%,#1b191c_50%,#19191c_100%)] p-4 md:p-5">
      <div className="relative flex flex-wrap items-center justify-between gap-4">
        <div className="flex min-w-[250px] items-center gap-3.5">
          <div className={`grid size-10 place-items-center rounded-lg border ${state.watcher === "watching" ? "border-[#653238] bg-[#492529] text-[#ff8b8f]" : "border-[#3c3538] bg-[#262326] text-[#a39da3]"}`}><Radio size={19} /></div>
          <div><div className="flex items-center gap-2"><span className="text-[13px] font-semibold">{state.watcher === "watching" ? t("대회 감시 중") : t("감시 중지됨")}</span>{state.watcher === "watching" && <span className="size-1.5 rounded-full bg-[#e9464c]" />}</div>{state.config.ctfd_url && <p className="mt-1 max-w-[520px] truncate text-[11px] text-[#aaa3a7]">{state.config.ctfd_url}</p>}</div>
        </div>
        <div className="flex items-center gap-5 text-[10px] text-[#969095]">
          <div className="hidden sm:block"><div className="fao-label mb-1">{t("확인 주기")}</div><span className="font-mono text-[#d7d0d3]">{t("{count}초 간격", { count: state.config.poll_interval_s })}</span></div>
          <div className="hidden sm:block"><div className="fao-label mb-1">{t("작업자")}</div><span className="font-mono text-[#d7d0d3]">{t("{count}명 실행 중", { count: state.live_agents })}</span></div>
          <span className={`flex items-center gap-1.5 rounded-md border px-2.5 py-1.5 font-semibold ${online ? "border-[#30473a] bg-[#1b2820] text-[#9bcea9]" : "border-[#493034] bg-[#271d20] text-[#e98b8f]"}`}><span className="size-1.5 rounded-full bg-current" />{online ? t("엔진 준비됨") : t("엔진 오프라인")}</span>
        </div>
      </div>
    </div>

    <div className="mb-5 flex flex-wrap items-center gap-x-5 gap-y-2 rounded-lg border border-[#2d2b2f] bg-[#19191c] px-4 py-2.5 text-[10px]">
      <span className="text-[#8f8b92]">{t("문제 {count}", { count: state.challenge_count })}</span><span className="hidden h-3 border-l border-[#39363b] sm:block" />
      <span className="text-[#8f8b92]">{t("대기 {count}", { count: state.queued_count })}</span><span className="hidden h-3 border-l border-[#39363b] sm:block" />
      <span className="text-[#8f8b92]">{t("풀이 중 {count} · 에이전트 {agents}", { count: state.active_challenges, agents: state.live_agents })}</span><span className="hidden h-3 border-l border-[#39363b] sm:block" />
      <span className="text-[#8f8b92]">{t("해결 {count}", { count: state.solved_count })}</span><span className="ml-auto font-mono text-[#bcb6bd]">${state.total_cost_usd.toFixed(2)} · {language === "en" ? "tokens" : "토큰"} {state.total_tokens.toLocaleString()}</span>
    </div>

    <div className="grid items-start gap-4 xl:grid-cols-[minmax(0,1.65fr)_minmax(300px,.85fr)]">
      <section data-thesis="queue" className="overflow-hidden rounded-lg border border-[#2d2b2f] bg-[#19191c]">
        <div className="flex items-center justify-between border-b border-[#2d2b2f] px-4 py-3.5 md:px-5">
          <div className="flex items-center gap-2"><h2 className="text-[13px] font-semibold">{t("문제 대기열")}</h2><span className="rounded bg-[#29272b] px-1.5 py-0.5 font-mono text-[9px] text-[#aaa5aa]">{queue.length}</span></div>
          <button onClick={() => setPage("Challenges")} className="flex items-center gap-1 text-[10px] font-semibold text-[#c88b8e] hover:text-[#ffb6b9]">{t("전체 문제")}<ArrowRight size={12} /></button>
        </div>
        {queue.length ? <div className="divide-y divide-[#29272b]">{queue.slice(0, 6).map((challenge) => <ChallengeRow key={challenge.name} challenge={challenge} busy={busy} onQueue={onQueue} onWriteup={onWriteup} compact />)}</div> : <EmptyState icon={FileSearch} title={t(state.challenge_count ? "대기 중인 문제가 없습니다" : "대기열이 비어 있습니다")} action={state.challenge_count ? undefined : <Button data-action="connect-ctfd" onClick={() => setPage("Providers")} size="sm" className="mt-3 h-8 bg-[#bd3037] text-[10px] text-white hover:bg-[#d63840]"><Plus size={12} />{t("CTFd 연결")}</Button>} />}
      </section>

      <section className="overflow-hidden rounded-lg border border-[#2d2b2f] bg-[#19191c]">
        <div className="flex items-center justify-between border-b border-[#2d2b2f] px-4 py-3.5">
          <div className="flex items-center gap-2"><h2 className="text-[13px] font-semibold">{t("병렬 에이전트")}</h2><span className={`flex items-center gap-1 text-[9px] font-semibold ${state.live_agents > 0 ? "text-[#e27a7f]" : "text-[#858187]"}`}><span className={`size-1 rounded-full ${state.live_agents > 0 ? "bg-[#e9464c]" : "bg-[#706d72]"}`} />{state.live_agents > 0 ? t("실행 중") : state.watcher === "watching" ? t("감시 중") : t("대기 중")}</span></div>
          <button onClick={() => setPage("Agents")} className="rounded p-1.5 text-[#8f8b92] hover:bg-[#28262a] hover:text-white"><ArrowUpRight size={14} /></button>
        </div>
        {active.length ? <div className="space-y-3 p-3.5">{active.slice(0, 4).map((challenge) => <WorkerCard key={challenge.name} challenge={challenge} />)}</div> : <EmptyState icon={Cpu} title={t("에이전트 대기 중")} />}
      </section>
    </div>

    <div className="mt-4 grid gap-4 xl:grid-cols-[1.65fr_.85fr]">
      <section className="rounded-lg border border-[#2d2b2f] bg-[#19191c]">
        <div className="flex items-center justify-between border-b border-[#2d2b2f] px-4 py-3.5 md:px-5"><h2 className="text-[13px] font-semibold">{t("풀이 현황")}</h2><span className="font-mono text-[10px] text-[#8f8b92]">{t("실시간")}</span></div>
        {state.solved_count ? <div className="grid grid-cols-3 divide-x divide-[#302d31] px-3 py-4"><div className="px-3"><div className="fao-label">{t("최초 해결")}</div><div className="mt-2 text-[22px] font-semibold tabular-nums">{state.solved_count}</div></div><div className="px-3"><div className="fao-label">{t("모델 토큰")}</div><div className="mt-2 text-[22px] font-semibold tabular-nums">{state.total_tokens.toLocaleString()}</div></div><div className="px-3"><div className="fao-label">{t("누적 비용")}</div><div className="mt-2 text-[22px] font-semibold tabular-nums">${state.total_cost_usd.toFixed(2)}</div></div></div> : <div className="flex items-center gap-3 px-5 py-5"><div className="grid size-9 place-items-center rounded-lg bg-[#242226] text-[#8d888f]"><Timer size={17} /></div><div className="text-[11px] font-medium text-[#cfcbcf]">{t("승인된 플래그 없음")}</div></div>}
      </section>
      <section className="rounded-lg border border-[#2d2b2f] bg-[#19191c]">
        <div className="flex items-center justify-between border-b border-[#2d2b2f] px-4 py-3.5"><h2 className="text-[13px] font-semibold">{t("활동 기록")}</h2><button onClick={() => setPage("Activity")} className="text-[10px] font-semibold text-[#c88b8e] hover:text-[#ffb6b9]">{t("로그 보기")}</button></div>
        {events.length ? <div className="divide-y divide-[#29272b]">{events.slice(-4).reverse().map((event, index) => <EventRow event={event} key={`${event.ts}-${index}`} />)}</div> : <div className="px-4 py-6 text-[10px] text-[#8f8b92]">{t("활동 기록 없음")}</div>}
      </section>
    </div>
  </>;
}

function ChallengeRow({ challenge, busy, onQueue, onWriteup, compact = false }: { challenge: Challenge; busy: string; onQueue: (name: string) => void; onWriteup?: (name: string) => void; compact?: boolean }) {
  const { t } = useI18n();
  const isActive = challenge.status === "solving";
  const isSolved = challenge.status === "solved";
  return <div className="group flex items-center gap-3 px-4 py-3 transition hover:bg-[#1e1d20] md:px-5">
    <div className={`grid size-8 shrink-0 place-items-center rounded-md border ${challenge.category.toLowerCase().includes("reverse") ? "border-[#39313f] bg-[#27232d] text-[#c0a2d1]" : challenge.category.toLowerCase().includes("crypto") ? "border-[#34374a] bg-[#222633] text-[#a9b1e2]" : "border-[#3c2e30] bg-[#292124] text-[#d9989b]"}`}><CategoryIcon category={challenge.category} /></div>
    <div className="min-w-0 flex-1"><div className="flex flex-wrap items-center gap-x-2 gap-y-1"><span className="truncate text-[12px] font-semibold text-[#e9e5e7]">{challenge.name}</span><span className="rounded border border-[#353237] bg-[#242226] px-1.5 py-0.5 text-[9px] text-[#aaa5ac]">{challenge.category}</span></div><div className="mt-1 flex items-center gap-3 text-[10px] text-[#8f8b92]"><span>{challenge.value ? `${challenge.value}${t("점")}` : t("—점")}</span><span>{challenge.solves}{t("회 해결")}</span>{Object.keys(challenge.agents || {}).length > 0 && <span>{Object.keys(challenge.agents).length}{t("개 모델")}</span>}{(challenge.result?.status === "cyber_safety_refused" || challenge.result?.status === "fallback_failed" || challenge.result?.status === "timeout") && <span className="text-[#e69a83]">{challenge.result.message || (challenge.result.timeout_reason ? `${t("시간 초과")} · ${challenge.result.timeout_reason}` : t("자동 재시도 종료"))}</span>}{challenge.result?.writeup_path ? <a href={`/api/writeups/${encodeURIComponent(challenge.result.writeup_path.split("/").at(-1)!.replace(/\.md$/, ""))}`} download className="inline-flex items-center gap-1 font-semibold text-[#ed969a] hover:text-[#ffc4c6]"><Download size={11} />{t("롸업 .md")}</a> : isSolved && onWriteup ? <button disabled={busy === `writeup-${challenge.name}`} onClick={() => onWriteup(challenge.name)} className="inline-flex items-center gap-1 font-semibold text-[#ed969a] hover:text-[#ffc4c6] disabled:opacity-50" title={t("승인된 풀이의 Markdown 롸업 생성")}>{busy === `writeup-${challenge.name}` ? <LoaderCircle size={11} className="animate-spin" /> : <FileText size={11} />}{t("롸업 생성")}</button> : null}{challenge.result?.writeup_status === "failed" && <span className="text-[#f08c90]">{t("롸업 생성 실패")}</span>}</div></div>
    <StatusPill status={challenge.status} />
    {!isActive && !isSolved && <button disabled={busy === `queue-${challenge.name}`} onClick={() => onQueue(challenge.name)} className="grid size-7 shrink-0 place-items-center rounded-md border border-transparent text-[#929097] opacity-0 transition hover:border-[#4c3033] hover:bg-[#302124] hover:text-[#f08b8f] group-hover:opacity-100 disabled:opacity-50" title={t("문제 대기열에 추가")}>{busy === `queue-${challenge.name}` ? <LoaderCircle size={13} className="animate-spin" /> : <ArrowRight size={14} />}</button>}
    {compact && isActive && <div className="flex min-w-[76px] items-center gap-1.5 text-[9px] font-semibold text-[#e68185]"><span className="size-1 rounded-full bg-[#ed444b]" />{Object.keys(challenge.agents).length}{t("개 에이전트")}</div>}
  </div>;
}

function CategoryIcon({ category }: { category: string }) {
  if (/reverse|reversing|binary/i.test(category)) return <Braces size={15} />;
  if (/crypto/i.test(category)) return <LockKeyhole size={14} />;
  if (/web/i.test(category)) return <Globe2 size={14} />;
  if (/pwn|binary exploitation/i.test(category)) return <SquareTerminal size={14} />;
  return <Shield size={14} />;
}

function StatusPill({ status }: { status: string }) {
  const { t } = useI18n();
  const style = status === "solving" ? "border-[#623338] bg-[#331f22] text-[#f08c90]" : status === "queued" ? "border-[#4a3c29] bg-[#2b261e] text-[#d7b77c]" : status === "solved" ? "border-[#304838] bg-[#202d24] text-[#97cda3]" : status === "blocked" ? "border-[#653c32] bg-[#35221e] text-[#f0a18d]" : status === "fallback_failed" ? "border-[#55412d] bg-[#30271f] text-[#d7b77c]" : status === "timeout" ? "border-[#623b31] bg-[#33231f] text-[#efaa87]" : status === "error" ? "border-[#653238] bg-[#321f22] text-[#f08c90]" : "border-[#39363b] bg-[#252327] text-[#a39ea5]";
  return <span className={`inline-flex h-5 shrink-0 items-center gap-1 rounded border px-1.5 py-0.5 text-[8px] font-bold tracking-[.06em] ${style}`}><span className={`size-1 rounded-full ${status === "solving" ? "bg-[#f05258]" : status === "queued" ? "bg-[#d5a340]" : status === "solved" ? "bg-[#70bf85]" : status === "blocked" ? "bg-[#e48368]" : status === "fallback_failed" ? "bg-[#d7a340]" : status === "timeout" ? "bg-[#ef9b6d]" : status === "error" ? "bg-[#f05258]" : "bg-[#858087]"}`} />{t(statusLabel(status))}</span>;
}

function WorkerCard({ challenge }: { challenge: Challenge }) {
  const { t } = useI18n();
  const agents = Object.entries(challenge.agents || {});
  return <div className="rounded-lg border border-[#302d31] bg-[#1b1a1d] p-3">
    <div className="mb-3 flex items-center justify-between gap-3"><div className="min-w-0"><div className="truncate text-[11px] font-semibold">{challenge.name}</div><div className="mt-1 text-[9px] text-[#8f8b92]">{challenge.category} · {challenge.value || "—"}{t("점")}</div></div><StatusPill status={challenge.status} /></div>
    {agents.length ? <div className="space-y-2">{agents.map(([model, data]) => <div key={model} className="flex items-center gap-2"><span className="grid size-5 shrink-0 place-items-center rounded bg-[#302124] font-mono text-[8px] font-bold text-[#ef9a9d]">{initials(model)}</span><span className="min-w-0 flex-1 truncate text-[9px] text-[#aaa5ac]">{shortModel(model)}</span><span className="flex items-center gap-1 text-[8px] text-[#89858c]"><span className={`size-1 rounded-full ${data.status === "running" ? "bg-[#ed454b]" : "bg-[#89858c]"}`} />{t(statusLabel(data.status || ""))} </span></div>)}</div> : <div className="text-[9px] text-[#89858c]">{t("솔버 시작 중…")}</div>}
  </div>;
}

function EmptyState({ icon: Icon, title, body, action }: { icon: React.ElementType; title: string; body?: string; action?: React.ReactNode }) {
  return <div className="flex min-h-[150px] flex-col items-center justify-center px-6 py-7 text-center"><span className="mb-3 grid size-9 place-items-center rounded-lg border border-[#302d31] bg-[#222125] text-[#8d888f]"><Icon size={17} /></span><div className="text-[11px] font-semibold text-[#d7d2d7]">{title}</div>{body && <p className="mt-1.5 max-w-[300px] text-[10px] leading-4 text-[#8f8b92]">{body}</p>}{action}</div>;
}

function EventRow({ event }: { event: EventItem }) {
  const { language } = useI18n();
  const bad = event.level === "ERROR" || event.level === "WARNING";
  const solved = /correct|solved|confirmed/i.test(event.message);
  return <div className="flex items-start gap-2.5 px-4 py-2.5"><span className={`mt-1.5 size-1.5 shrink-0 rounded-full ${bad ? "bg-[#e3545a]" : solved ? "bg-[#78c18b]" : "bg-[#c35f65]"}`} /><div className="min-w-0 flex-1"><div className="line-clamp-2 text-[10px] leading-4 text-[#c1bcc2]">{event.message}</div><div className="mt-1 font-mono text-[9px] text-[#8d8990]">{timeLabel(event.ts, language)}</div></div></div>;
}

function ChallengeView({ state, query, setQuery, challenges, busy, onQueue, onWriteup }: { state: AppState; query: string; setQuery: (value: string) => void; challenges: Challenge[]; busy: string; onQueue: (name: string) => void; onWriteup: (name: string) => void }) {
  const { t } = useI18n();
  const categories = Array.from(new Set(state.challenges.map((challenge) => challenge.category))).filter(Boolean);
  return <>
    <SectionHeading title={t("문제")} action={<div className="flex items-center gap-2 rounded-md border border-[#39363b] bg-[#1a191c] px-2.5 py-2 text-[10px] text-[#a7a2a8]"><ListFilter size={13} />{t("분야 {count}개", { count: categories.length })}</div>} />
    <div className="mb-4 flex flex-wrap items-center justify-between gap-3 rounded-lg border border-[#2d2b2f] bg-[#19191c] px-3 py-2.5">
      <div className="relative min-w-[240px] flex-1 sm:max-w-[360px]"><Search size={14} className="absolute left-2.5 top-1/2 -translate-y-1/2 text-[#8f8b92]" /><Input value={query} onChange={(event) => setQuery(event.target.value)} placeholder={t("문제명 또는 분야 검색")} className="h-8 border-[#343136] bg-[#141316] pl-8 text-[11px] placeholder:text-[#8d8990]" /></div>
      <div className="flex items-center gap-3 text-[10px] text-[#8d888f]"><span><b className="text-[#e5e0e4]">{state.active_challenges}</b> {t("풀이 중")}</span><span><b className="text-[#e5e0e4]">{state.queued_count}</b> {t("대기")}</span><span><b className="text-[#e5e0e4]">{state.solved_count}</b> {t("해결")}</span></div>
    </div>
    <div className="overflow-hidden rounded-lg border border-[#2d2b2f] bg-[#19191c]">
      <div className="grid grid-cols-[minmax(0,1fr)_110px_80px] border-b border-[#2d2b2f] bg-[#1c1b1e] px-4 py-2.5 text-[9px] font-bold uppercase tracking-[.12em] text-[#8f8b92] md:grid-cols-[minmax(0,1fr)_110px_80px_105px]"><span>{t("문제")}</span><span>{t("상태")}</span><span className="text-right md:text-left">{t("해결 수")}</span><span className="hidden md:block">{t("분야 · 점수")}</span></div>
      {challenges.length ? challenges.map((challenge) => <div key={challenge.name} className="grid grid-cols-[minmax(0,1fr)_110px_80px] items-center border-b border-[#29272b] last:border-0 md:grid-cols-[minmax(0,1fr)_110px_80px_105px]"><div className="min-w-0"><ChallengeRow challenge={challenge} busy={busy} onQueue={onQueue} onWriteup={onWriteup} /></div><div><StatusPill status={challenge.status} /></div><div className="pr-4 text-right text-[10px] text-[#a49fa6] md:text-left">{challenge.solves}</div><div className="hidden text-[10px] text-[#a49fa6] md:block">{challenge.value ? `${challenge.value}${t("점")}` : t("—점")}</div></div>) : <EmptyState icon={FileSearch} title={t(query ? "일치하는 문제가 없습니다" : "불러온 문제가 없습니다")} />}
    </div>
  </>;
}

function AgentsView({ challenges, agents, traceTarget, setTraceTarget, traces, bumpText, setBumpText, busy, onBump }: { challenges: Challenge[]; agents: { challenge: Challenge; model: string; agent: AgentStatus }[]; traceTarget: { challenge: string; model: string } | null; setTraceTarget: (target: { challenge: string; model: string } | null) => void; traces: TraceEvent[]; bumpText: string; setBumpText: (value: string) => void; busy: string; onBump: (challenge: string, model: string) => void }) {
  const { t } = useI18n();
  const selected = traceTarget && agents.find((item) => item.challenge.name === traceTarget.challenge && item.model === traceTarget.model);
  const webCoverage = buildWebCoverage(traces);
  return <>
    <SectionHeading title={t("에이전트")} action={<span className="flex items-center gap-2 rounded-md border border-[#3b2c2f] bg-[#281c1f] px-2.5 py-2 text-[10px] font-semibold text-[#e78b8f]"><span className="size-1.5 rounded-full bg-[#ec454b]" />{agents.length}{t("개 에이전트")}</span>} />
    <div className="grid items-start gap-4 xl:grid-cols-[minmax(300px,.8fr)_minmax(0,1.2fr)]">
      <div className="overflow-hidden rounded-lg border border-[#2d2b2f] bg-[#19191c]">
        <div className="border-b border-[#2d2b2f] px-4 py-3.5"><h2 className="text-[12px] font-semibold">{t("활성 에이전트")}</h2></div>
        {agents.length ? <div className="divide-y divide-[#29272b]">{agents.map(({ challenge, model, agent }) => <button key={`${challenge.name}-${model}`} onClick={() => setTraceTarget({ challenge: challenge.name, model })} className={`flex w-full items-center gap-2.5 px-4 py-3 text-left transition hover:bg-[#211f22] ${traceTarget?.model === model && traceTarget.challenge === challenge.name ? "bg-[#282023]" : ""}`}><span className="grid size-7 shrink-0 place-items-center rounded-md border border-[#4a3033] bg-[#302124] font-mono text-[9px] font-bold text-[#ed9b9e]">{initials(model)}</span><span className="min-w-0 flex-1"><span className="block truncate text-[10px] font-semibold text-[#ddd8dd]">{shortModel(model)}</span><span className="mt-1 block truncate text-[9px] text-[#8f8b92]">{challenge.name} · {challenge.category}</span></span><span className="flex items-center gap-1 text-[8px] text-[#9b969d]"><span className={`size-1 rounded-full ${agent.status === "running" ? "bg-[#ec454b]" : "bg-[#89858c]"}`} />{t(statusLabel(agent.status || ""))} </span><ChevronRight size={13} className="text-[#858088]" /></button>)}</div> : <EmptyState icon={Bot} title={t("실행 중인 에이전트 없음")} />}
      </div>
      <div className="overflow-hidden rounded-lg border border-[#2d2b2f] bg-[#19191c]">
        <div className="flex items-center justify-between border-b border-[#2d2b2f] px-4 py-3.5"><div><h2 className="text-[12px] font-semibold">{t("풀이 기록")}</h2>{traceTarget && <p className="mt-1 truncate text-[10px] text-[#8f8b92]">{traceTarget.challenge} / {shortModel(traceTarget.model)}</p>}</div><button onClick={() => { if (traceTarget) setTraceTarget({ ...traceTarget }); }} className="rounded p-1.5 text-[#8f8b92] hover:bg-[#2a282c] hover:text-white"><RefreshCw size={13} /></button></div>
        {traceTarget ? <>
          <div className="scrollbar-thin max-h-[430px] min-h-[230px] space-y-2 overflow-auto bg-[#141316] p-3">{traces.length ? traces.slice(-40).map((event, index) => <TraceRow key={`${event.ts}-${index}`} event={event} />) : <div className="grid h-[210px] place-items-center text-[10px] text-[#8f8b92]">{t("첫 도구 호출 대기 중…")}</div>}</div>
          <div className="border-t border-[#302d31] p-3.5"><div className="mb-2 flex items-center gap-1.5 text-[9px] font-bold uppercase tracking-[.12em] text-[#8c878e]"><MessageSquareText size={12} />{t("코디네이터 지시")}</div><div className="flex gap-2"><textarea value={bumpText} onChange={(event) => setBumpText(event.target.value)} placeholder={t("추가 지시를 입력하세요")} className="min-h-9 flex-1 resize-y rounded-md border border-[#39363b] bg-[#141316] px-2.5 py-2 text-[10px] text-[#e3dee2] outline-none placeholder:text-[#8d8990] focus:border-[#914047]" /><Button disabled={!bumpText.trim() || busy.startsWith("bump-")} onClick={() => onBump(traceTarget.challenge, traceTarget.model)} size="sm" className="h-9 bg-[#bd3037] px-3 text-[10px] text-white hover:bg-[#d63840]"><ArrowUpRight size={13} />{t("보내기")}</Button></div></div>
        </> : <EmptyState icon={Terminal} title={t("선택된 풀이 기록 없음")} />}
      </div>
    </div>
    {traceTarget && webCoverage.length > 0 && <section className="mt-4 overflow-hidden rounded-lg border border-[#2d2b2f] bg-[#19191c]"><div className="flex items-center justify-between border-b border-[#2d2b2f] px-4 py-3"><h2 className="text-[12px] font-semibold">{t("웹 요청 분석")}</h2><span className="font-mono text-[9px] text-[#8f898f]">{t("호출 경로 {count}개", { count: webCoverage.length })}</span></div><div className="grid grid-cols-[74px_minmax(120px,.7fr)_minmax(0,1.3fr)_70px] border-b border-[#2b292d] bg-[#1d1c1f] px-4 py-2 text-[8px] font-bold uppercase tracking-[.12em] text-[#8f8b92]"><span>{t("방식")}</span><span>{t("경로")}</span><span>{t("매개변수")}</span><span className="text-right">{t("호출 수")}</span></div>{webCoverage.map((row) => <div key={`${row.method}-${row.path}`} className="grid grid-cols-[74px_minmax(120px,.7fr)_minmax(0,1.3fr)_70px] items-center border-b border-[#29272b] px-4 py-2.5 last:border-0"><span className="font-mono text-[9px] text-[#cd8b8f]">{row.method}</span><span className="truncate font-mono text-[9px] text-[#cac4ca]">{row.path}</span><span className="truncate font-mono text-[9px] text-[#928d94]">{row.params.join(", ") || "—"}</span><span className="text-right font-mono text-[9px] text-[#bdb7be]">{row.calls}</span></div>)}</section>}
    <div className="mt-4 grid gap-4 lg:grid-cols-2">{challenges.map((challenge) => <WorkerCard key={challenge.name} challenge={challenge} />)}</div>
  </>;
}

function buildWebCoverage(events: TraceEvent[]) {
  const coverage = new Map<string, { method: string; path: string; params: Set<string>; calls: number }>();
  for (const event of events) {
    if (event.type !== "tool_call" || event.tool !== "web_fetch" || !event.args) continue;
    try {
      const args = JSON.parse(event.args) as { url?: string; method?: string };
      if (!args.url) continue;
      const url = new URL(args.url);
      const method = (args.method || "GET").toUpperCase();
      const key = `${method} ${url.pathname}`;
      const row = coverage.get(key) || { method, path: url.pathname, params: new Set<string>(), calls: 0 };
      url.searchParams.forEach((_value, name) => row.params.add(name));
      row.calls += 1;
      coverage.set(key, row);
    } catch { /* malformed requests remain visible in the underlying trace */ }
  }
  return Array.from(coverage.values()).map((row) => ({ ...row, params: Array.from(row.params) })).sort((a, b) => a.path.localeCompare(b.path));
}

function TraceRow({ event }: { event: TraceEvent }) {
  const { t, language } = useI18n();
  const type = event.type || "event";
  const title = type === "tool_call" ? `${t("도구 호출")} · ${event.tool}` : type === "tool_result" ? `${t("도구 결과")} · ${event.tool}` : type.replaceAll("_", " ").toUpperCase();
  const content = type === "tool_call" ? event.args : type === "tool_result" ? event.result : event.text || JSON.stringify(event).slice(0, 500);
  return <div className="rounded-md border border-[#302d31] bg-[#1b1a1d] px-2.5 py-2"><div className="flex items-center justify-between gap-2"><span className={`text-[8px] font-bold tracking-[.1em] ${type === "tool_result" ? "text-[#a5c398]" : type === "error" ? "text-[#ef7c82]" : "text-[#d18a8e]"}`}>{title}</span><span className="font-mono text-[8px] text-[#89858c]">{event.ts ? timeLabel(event.ts, language) : `step ${event.step || "—"}`}</span></div>{content && <pre className="scrollbar-thin mt-1.5 max-h-28 overflow-auto whitespace-pre-wrap break-all font-mono text-[9px] leading-4 text-[#aaa5ac]">{content}</pre>}</div>;
}

function ProviderView({ form, setForm, config, busy, modelCatalog, modelCatalogError, onLoadModels, onSave, onTestCTFd, onTestProvider, onConnectChatGPT }: { form: ProviderForm; setForm: React.Dispatch<React.SetStateAction<ProviderForm>>; config: ProviderConfig; busy: string; modelCatalog: ModelOption[]; modelCatalogError: string; onLoadModels: () => void; onSave: () => void; onTestCTFd: () => void; onTestProvider: (provider: "codex" | "openai" | "ollama") => void; onConnectChatGPT: () => void }) {
  const { t } = useI18n();
  const patch = <K extends keyof ProviderForm>(key: K, value: ProviderForm[K]) => setForm((old) => ({ ...old, [key]: value }));
  const selectedModels = form.models.split(/\r?\n/).map((model) => model.trim()).filter(Boolean);
  const options = [...modelCatalog].sort((a, b) => Number(Boolean(b.default)) - Number(Boolean(a.default)) || a.name.localeCompare(b.name));
  const optionBySpec = new Map(options.map((option) => [option.spec, option]));
  const connectSaved = config.has_ctfd_token || config.has_ctfd_login;
  const authSaved = form.ctfd_auth_mode === "token" ? config.has_ctfd_token : config.has_ctfd_login;
  const recommended = options.filter((option) => option.provider === "codex" && ["gpt-daybreak-blue-latest", "gpt-6-luna"].includes(option.model));
  const addModel = (spec: string) => {
    if (spec && !selectedModels.includes(spec)) patch("models", [...selectedModels, spec].join("\n"));
  };
  const removeModel = (spec: string) => patch("models", selectedModels.filter((model) => model !== spec).join("\n"));

  return <>
    <SectionHeading title={t("연동 설정")} action={<Button disabled={busy === "save-config"} onClick={onSave} size="sm" className="h-8 gap-1.5 bg-[#bd3037] px-3 text-[10px] font-bold text-white hover:bg-[#d63840]">{busy === "save-config" ? <LoaderCircle size={13} className="animate-spin" /> : <Check size={13} />}{t("설정 저장")}</Button>} />
    <div className="grid items-start gap-3 xl:grid-cols-[minmax(0,1.25fr)_minmax(280px,.75fr)]">
      <div className="space-y-3">
        <section className="overflow-hidden rounded-lg border border-[#2d2b2f] bg-[#19191c]">
          <div className="flex items-start justify-between gap-3 border-b border-[#2d2b2f] px-4 py-3"><div className="flex items-center gap-2.5"><span className="grid size-8 place-items-center rounded-md bg-[#282124] text-[#e08b8f]"><Globe2 size={15} /></span><h2 className="text-[12px] font-semibold">{t("CTFd 대회")}</h2></div><span className={`rounded border px-1.5 py-1 text-[8px] font-bold ${connectSaved ? "border-[#304838] bg-[#202d24] text-[#8fca9e]" : "border-[#39363b] bg-[#252327] text-[#a39ea5]"}`}>{connectSaved ? t("연결됨") : t("설정 필요")}</span></div>
          <div className="space-y-3 p-4">
            <Field label={t("대회 주소")}><Input value={form.ctfd_url} onChange={(event) => patch("ctfd_url", event.target.value)} placeholder="https://ctf.example.org/ctfd/challenges" className="field-input" /></Field>
            <div><span className="mb-1.5 block text-[10px] font-semibold text-[#c7c2c7]">{t("CTFd 인증 방식")}</span><div className="inline-flex rounded-md border border-[#39363b] bg-[#141316] p-0.5">{(["login", "token"] as const).map((mode) => <button key={mode} type="button" onClick={() => patch("ctfd_auth_mode", mode)} className={`rounded px-3 py-1.5 text-[10px] font-semibold transition ${form.ctfd_auth_mode === mode ? "bg-[#3b2225] text-[#ffb2b4]" : "text-[#969198] hover:text-white"}`}>{mode === "login" ? t("계정 로그인") : t("API 토큰")}</button>)}</div></div>
            {form.ctfd_auth_mode === "login" ? <div className="grid gap-3 md:grid-cols-2"><Field label={t("CTFd 사용자명 또는 팀명")}><Input value={form.ctfd_user} onChange={(event) => patch("ctfd_user", event.target.value)} placeholder={config.has_ctfd_login ? t("저장된 계정") : t("사용자명 또는 팀명")} autoComplete="username" className="field-input" /></Field><Field label={t("CTFd 비밀번호")}><Input type="password" value={form.ctfd_pass} onChange={(event) => patch("ctfd_pass", event.target.value)} placeholder={config.has_ctfd_login ? t("저장된 비밀번호") : t("비밀번호")} autoComplete="current-password" className="field-input" /></Field></div> : <Field label={t("CTFd API 토큰")} hint={config.has_ctfd_token ? t("저장된 토큰 유지 · 새 값 입력 시 교체") : t("CTFd 프로필에서 발급한 API 토큰")}><Input type="password" value={form.ctfd_token} onChange={(event) => patch("ctfd_token", event.target.value)} placeholder={config.has_ctfd_token ? t("저장된 토큰") : t("API 토큰")} autoComplete="new-password" className="field-input" /></Field>}
          </div>
          <div className="flex flex-wrap items-center justify-between gap-3 border-t border-[#2d2b2f] bg-[#171619] px-4 py-3"><div className="flex items-center gap-2 text-[9px] text-[#8e8990]"><Shield size={12} className="text-[#78bb8a]" />{t("확인 후 이 기기에 저장")} · {authSaved ? t("인증 정보 저장됨") : t("인증 정보 필요")}</div><Button disabled={!form.ctfd_url || busy === "test-ctfd"} onClick={onTestCTFd} size="sm" className="h-8 gap-1.5 bg-[#c83037] px-3 text-[10px] font-bold text-white hover:bg-[#e23b43]">{busy === "test-ctfd" ? <LoaderCircle size={12} className="animate-spin" /> : <Wifi size={12} />}{connectSaved ? t("CTFd 다시 연결") : t("CTFd 연결")}</Button></div>
        </section>

        <section className="overflow-hidden rounded-lg border border-[#2d2b2f] bg-[#19191c]">
          <div className="flex items-center justify-between gap-3 border-b border-[#2d2b2f] px-4 py-3"><div className="flex items-center gap-2.5"><span className="grid size-8 place-items-center rounded-md bg-[#282124] text-[#e08b8f]"><Bot size={15} /></span><h2 className="text-[12px] font-semibold">{t("모델 병렬 실행")}</h2></div><Button onClick={onLoadModels} disabled={busy === "load-models"} variant="outline" size="sm" className="h-7 gap-1.5 border-[#3b373d] bg-[#211f22] px-2 text-[9px] text-[#d8d2d8] hover:bg-[#2b282d]">{busy === "load-models" ? <LoaderCircle size={11} className="animate-spin" /> : <RefreshCw size={11} />}{t("새로고침")}</Button></div>
          <div className="space-y-3 p-4">
            {modelCatalogError && <div className="flex items-center justify-between gap-3 rounded-md border border-[#493034] bg-[#241b1e] px-3 py-2 text-[9px] text-[#d99da0]"><span>{modelCatalogError}</span><span className="shrink-0">{t("ChatGPT 연결 확인")}</span></div>}
            <Field label={t("모델 추가")}><select aria-label={t("사용 가능한 모델 추가")} value="" onChange={(event) => addModel(event.target.value)} className="field-input"><option value="">{t("모델 선택…")}</option>{["codex", "openai", "ollama"].map((provider) => { const group = options.filter((option) => option.provider === provider); return group.length ? <optgroup key={provider} label={provider === "codex" ? t("ChatGPT 플랜") : provider === "openai" ? "OpenAI API" : "Ollama"}>{group.map((option) => <option key={option.spec} value={option.spec} disabled={selectedModels.includes(option.spec)}>{option.name}{option.default ? ` · ${t("기본 모델")}` : ""}</option>)}</optgroup> : null; })}</select></Field>
            <div className="flex flex-wrap gap-1.5">{selectedModels.map((spec) => { const option = optionBySpec.get(spec); return <span key={spec} className="inline-flex max-w-full items-center gap-1.5 rounded border border-[#493034] bg-[#2a1d20] px-2 py-1 text-[9px] text-[#f0c4c6]"><span className="truncate">{option?.name || spec}</span><button type="button" onClick={() => removeModel(spec)} aria-label={`${option?.name || spec} 제거`} className="text-[#bd898d] hover:text-white"><X size={11} /></button></span>; })}</div>
            {recommended.length > 1 && <button type="button" onClick={() => patch("models", recommended.map((option) => option.spec).join("\n"))} className="text-[9px] font-semibold text-[#e18a8f] hover:text-[#ffc1c3]">{t("Daybreak + Luna 기본 조합 적용")}</button>}
            <div className="grid gap-3 border-t border-[#2d2b2f] pt-3 md:grid-cols-2">
              <Field label={t("동시 풀이 작업 수")}><Input type="number" min="1" max="48" value={form.max_concurrent_challenges} onChange={(event) => patch("max_concurrent_challenges", event.target.value)} className="field-input" /><p className="mt-1.5 text-[10px] leading-relaxed text-[#8f8b92]">{t("최대 48개 · 문제마다 선택한 모델 수만큼 샌드박스가 실행됩니다.")}</p></Field>
              <Field label={t("CTFd 확인 간격")}><div className="relative"><Input type="number" min="1" max="10" step="0.5" value={form.poll_interval_s} onChange={(event) => patch("poll_interval_s", event.target.value)} className="field-input pr-10" /><span className="absolute right-3 top-1/2 -translate-y-1/2 text-[10px] text-[#8f8b92]">{t("초")}</span></div></Field>
              <Field label={t("샌드박스 선택")} hint={t("자동 모드는 문제 유형과 바이너리 아키텍처를 보고 Ghidra/QEMU 이미지를 선택합니다. 이미지는 미리 빌드되어 있어야 합니다.")}><select value={form.sandbox_image} onChange={(event) => patch("sandbox_image", event.target.value)} className="field-input"><option value="auto">{t("자동 선택")}</option><option value="fuckingoffensive-sandbox">{t("기본 이미지 고정")}</option><option value="fuckingoffensive-sandbox-ghidra">{t("Ghidra 이미지 고정")}</option><option value="fuckingoffensive-sandbox-qemu">{t("QEMU 이미지 고정")}</option><option value="fuckingoffensive-sandbox-ghidra-qemu">{t("Ghidra + QEMU 이미지 고정")}</option></select></Field>
              <Field label={t("ChatGPT 사이버 프로필")}><select value={form.cyber_access_program} onChange={(event) => patch("cyber_access_program", event.target.value as ProviderForm["cyber_access_program"])} className="field-input"><option value="standard">{t("표준")}</option><option value="daybreakBlue">Daybreak Blue</option></select><p className="mt-1.5 text-[10px] leading-relaxed text-[#8f8b92]">{t("계정에 승인된 접근 프로필을 각 모델 요청에 지정합니다.")}</p></Field>
              <Field label={t("AI 코디네이터 모델")}><select value={form.coordinator_model} onChange={(event) => patch("coordinator_model", event.target.value)} className="field-input"><option value="">{t("사용 안 함")}</option>{form.coordinator_model && !options.some((option) => option.model === form.coordinator_model) && <option value={form.coordinator_model}>{form.coordinator_model} · {t("저장됨")}</option>}{options.filter((option) => option.provider === "codex").map((option) => <option key={option.spec} value={option.model}>{option.name}</option>)}</select></Field>
              <label className="flex cursor-pointer items-center gap-2.5 rounded-md border border-[#393236] bg-[#201b1e] p-3"><input type="checkbox" checked={form.auto_submit} onChange={(event) => patch("auto_submit", event.target.checked)} className="accent-[#d9363d]" /><span className="text-[10px] font-semibold text-[#e6dfe3]">{t("후보 플래그 자동 제출")}</span></label>
            </div>
          </div>
        </section>
      </div>

      <div className="space-y-3">
        <ProviderCard icon={Command} title={t("ChatGPT 플랜")} badge={t("OAuth 연결")} status={config.chatgpt_connected && config.chatgpt_plan_usage_enabled ? `${t("연결됨")}${config.chatgpt_email ? ` · ${config.chatgpt_email}` : ""}` : modelCatalogError ? t("연결 필요") : t("미연결")} busy={busy === "connect-codex" || busy === "test-codex"} onTest={onConnectChatGPT} actionLabel={config.chatgpt_connected ? t("연결 상태 확인") : t("ChatGPT로 계속하기")} />
        <p className="-mt-1 px-1 text-[9px] leading-4 text-[#8f8b92]">{t("브라우저에서 로그인한 뒤 OFFENSIVESOLVER의 ChatGPT 플랜 사용을 승인하세요. 선택한 모델 요청은 ChatGPT 플랜 사용량에 포함되며, 대화 기록 접근 권한은 요청하지 않습니다.")}</p>
        <section className="overflow-hidden rounded-lg border border-[#2d2b2f] bg-[#19191c]">
          <div className="border-b border-[#2d2b2f] px-4 py-3"><div className="flex items-center gap-2.5"><span className="grid size-8 place-items-center rounded-md bg-[#282124] text-[#e08b8f]"><KeyRound size={15} /></span><h2 className="text-[12px] font-semibold">{t("OpenAI 호환 API")}</h2></div></div>
          <div className="space-y-3 p-4"><Field label={t("API 기본 주소")}><Input value={form.openai_base_url} onChange={(event) => patch("openai_base_url", event.target.value)} className="field-input" /></Field><Field label={t("API 키")} hint={config.has_openai_key ? t("저장된 API 키 · 비워 두면 유지") : t("모델을 불러오려면 API 키 입력")}><Input type="password" value={form.openai_api_key} onChange={(event) => patch("openai_api_key", event.target.value)} placeholder={config.has_openai_key ? t("저장된 API 키") : t("API 키")} autoComplete="new-password" className="field-input" /></Field><Button disabled={busy === "test-openai"} onClick={() => onTestProvider("openai")} variant="outline" size="sm" className="h-7 gap-1.5 border-[#3b373d] bg-[#211f22] text-[9px] text-[#d8d2d8] hover:bg-[#2b282d]">{busy === "test-openai" ? <LoaderCircle size={12} className="animate-spin" /> : <Wifi size={12} />}{t("저장 후 연결 확인")}</Button></div>
        </section>
        <section className="overflow-hidden rounded-lg border border-[#2d2b2f] bg-[#19191c]">
          <div className="border-b border-[#2d2b2f] px-4 py-3"><div className="flex items-center gap-2.5"><span className="grid size-8 place-items-center rounded-md bg-[#282124] text-[#e08b8f]"><Cpu size={15} /></span><h2 className="text-[12px] font-semibold">Ollama / {t("로컬 서버")}</h2></div></div>
          <div className="space-y-3 p-4"><Field label={t("API 기본 주소")}><Input value={form.ollama_base_url} onChange={(event) => patch("ollama_base_url", event.target.value)} className="field-input" /></Field><Field label={t("API 키")} hint={t("기본값: ollama")}><Input type="password" value={form.ollama_api_key} onChange={(event) => patch("ollama_api_key", event.target.value)} placeholder="ollama" autoComplete="new-password" className="field-input" /></Field><Button disabled={busy === "test-ollama"} onClick={() => onTestProvider("ollama")} variant="outline" size="sm" className="h-7 gap-1.5 border-[#3b373d] bg-[#211f22] text-[9px] text-[#d8d2d8] hover:bg-[#2b282d]">{busy === "test-ollama" ? <LoaderCircle size={12} className="animate-spin" /> : <Wifi size={12} />}{t("저장 후 연결 확인")}</Button></div>
        </section>
      </div>
    </div>
  </>;
}
function Field({ label, hint, children }: { label: string; hint?: string; children: React.ReactNode }) {
  return <label className="block"><span className="mb-1.5 block text-[10px] font-semibold text-[#c7c2c7]">{label}</span>{children}{hint && <span className="mt-1.5 block text-[9px] leading-4 text-[#8f8b92]">{hint}</span>}</label>;
}

function ProviderCard({ icon: Icon, title, badge, status, busy, onTest, actionLabel }: { icon: React.ElementType; title: string; badge: string; status: string; busy: boolean; onTest: () => void; actionLabel: string }) {
  return <section className="overflow-hidden rounded-lg border border-[#2d2b2f] bg-[#19191c]"><div className="flex items-center justify-between gap-3 p-4"><div className="flex items-center gap-2.5"><span className="grid size-8 shrink-0 place-items-center rounded-md bg-[#282124] text-[#e08b8f]"><Icon size={15} /></span><h2 className="text-[12px] font-semibold">{title}</h2></div><span className="rounded border border-[#37343a] bg-[#242226] px-1.5 py-1 text-[8px] font-bold text-[#a7a2a8]">{badge}</span></div><div className="flex items-center justify-between border-t border-[#2d2b2f] bg-[#171619] px-4 py-2.5"><span className="flex items-center gap-1.5 text-[9px] text-[#8b878d]"><span className={`size-1.5 rounded-full ${status.includes("불러옴") ? "bg-[#7cc08d]" : "bg-[#8b878d]"}`} />{status}</span><Button onClick={onTest} disabled={busy} size="sm" variant="outline" className="h-7 gap-1.5 border-[#39363b] bg-[#211f22] text-[9px] text-[#d8d2d8] hover:bg-[#2b282d]">{busy ? <LoaderCircle size={12} className="animate-spin" /> : <Wifi size={12} />}{busy ? "로그인 중…" : actionLabel}</Button></div></section>;
}

function ActivityView({ events }: { events: EventItem[] }) {
  const { t, language } = useI18n();
  const newest = [...events].reverse();
  return <>
    <SectionHeading title={t("활동 기록")} action={<span className="rounded border border-[#353237] bg-[#1b1a1d] px-2 py-1.5 font-mono text-[9px] text-[#8d888f]">{t("기록 {count}건", { count: events.length })}</span>} />
    <div className="overflow-hidden rounded-lg border border-[#2d2b2f] bg-[#19191c]">
      <div className="grid grid-cols-[88px_64px_minmax(0,1fr)] border-b border-[#2d2b2f] bg-[#1d1c1f] px-4 py-2.5 text-[9px] font-bold uppercase tracking-[.12em] text-[#8f8b92]"><span>{t("시간")}</span><span>{t("수준")}</span><span>{t("내용")}</span></div>
      {newest.length ? newest.map((event, index) => <div key={`${event.ts}-${index}`} className="grid grid-cols-[88px_64px_minmax(0,1fr)] items-start border-b border-[#29272b] px-4 py-3 last:border-0"><span className="font-mono text-[9px] text-[#8f8b92]">{timeLabel(event.ts, language)}</span><span className={`text-[8px] font-bold ${event.level === "ERROR" ? "text-[#f08084]" : event.level === "WARNING" ? "text-[#d8b678]" : "text-[#8fbb99]"}`}>{t(eventLevelLabel(event.level))}</span><span className="break-words text-[10px] leading-4 text-[#c2bdc2]">{event.message}</span></div>) : <EmptyState icon={Activity} title={t("기록된 활동 없음")} />}
    </div>
  </>;
}
