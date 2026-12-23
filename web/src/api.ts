export type Status = "answered" | "abandoned_queue" | "abandoned_ivr" | "no_answer" | "busy" | "voicemail";

export interface CallRow {
  id: number;
  start_time: string;
  direction: "inbound" | "outbound" | "internal";
  entry: string;
  customer_number: string | null;
  queue_number: string | null;
  agent_ext: string | null;
  agent_name: string | null;
  answered_by_agent: boolean;
  status: Status;
  ivr_seconds: number;
  wait_seconds: number;
  talk_seconds: number;
  total_seconds: number;
  has_recording: boolean;
  transcript_match: boolean;   // the row came from a transcript word search (badge only, no snippet)
  ring: RingInfo | null;       // outbound only (spec 2026-11-15-ring-time)
}

// spec 2026-11-15-ring-time: who ended an outbound call, and early hang-ups that did not count as a try
export type HangupBy = "agent" | "customer" | "busy";
export interface RingInfo { ring_seconds: number; hangup_by: HangupBy | null; answered: boolean; early_hangup: boolean }
export interface EarlyTries { count: number; last_ring_seconds: number; last_time: string; last_call_id: number;
  last_by_ext: string | null }

export interface TranscriptSegment {
  seq: number;
  start: number;
  end: number;
  speaker: string | null;
  dropped: boolean;            // silence / unclear window: no text
  text: string;
}

export interface Transcript {
  call_id: number;
  status: "queued" | "running" | "done" | "error" | "skipped";
  model: string;
  created_at: string | null;
  dropped_windows: number;
  split?: boolean;              // diarization: lines are agent / customer, not 30 s windows
  speaker_unsure?: boolean;     // the agent could not be told apart: "متحدث 1 / 2"
  segments: TranscriptSegment[];
}

export interface Leg {
  id: number;
  kind: "ivr" | "queue" | "extension" | "external" | "voicemail";
  start_time: string;
  to_number: string | null;
  disposition: string | null;
  duration: number | null;
  ring_duration: number | null;
  talk_duration: number | null;
  reason: string | null;
}

export interface CallDetail extends CallRow { legs: Leg[] }
export interface CallPage { total: number; page: number; page_size: number; items: CallRow[] }
export interface Summary { total: number; by_status: Record<Status, number> }
export interface Agent { ext: string; name: string; team: string | null }
export interface Me { username: string; role: string; ext: string | null; listen?: boolean }  // listen: show «استماع» (staff, LISTEN_ENABLED)

export interface Filters {
  from: string;
  to: string;
  agent: string;
  status: string;
  direction: string;
  q: string;
  words: string;               // transcript words: sent to the API only, never put in the page URL
}

export interface FirstSpeakerRow {
  id: number; n: number; call_id: number; agent_ext: string | null; direction: string | null;
  has_recording: boolean; first_speaker: "agent" | "customer" | "skip" | null;
  system?: "agent" | "customer" | "unsure" | "not_split";   // only once every row is answered (not on skipped rows)
}
export interface FirstSpeakerList {
  rows: FirstSpeakerRow[]; answered: number; total: number;
  score: { right: number; wrong: number; unsure: number; not_split: number;
           scored: number; skipped: number; target: number } | null;
}

export interface GoldClip {
  id: number;
  call_id: number;
  seconds: number;
  has_text: boolean;
  typed_at: string | null;
  agent_ext: string | null;
  direction: string | null;
  reference_text?: string;
  draft_text?: string;              // machine draft (goldset drafts), shown only until the admin saves a text
}

export interface KpiSummary {
  calls: number;
  answered: number;
  unanswered: number;
  answer_rate: number | null;
  aht: number | null;
  avg_ring: number | null;
  outbound: number;
  outbound_answered: number;
  outbound_aht: number | null;
  early_hangups: number;
  proper_rate: number | null;
  outbound_avg_ring: number | null;
  repeats: number;
  repeats_unattributed: number | null;
  satisfaction: number | null;
}

export interface KpiAgent {
  ext: string;
  name: string;
  team: string;
  calls: number;
  aht: number | null;
  missed_rings: number;
  outbound: number;
  outbound_answered: number;
  outbound_aht: number | null;
  early_hangups: number;
  proper_rate: number | null;
  outbound_avg_ring: number | null;
  repeats: number;
}

export interface KpiPeriod { kind: "week" | "month" | "range"; start: string; end: string; partial: boolean }

export interface KpiReport {
  period: KpiPeriod;
  previous_period: KpiPeriod;
  scope: { team: string | null; agent: string | null };
  trusted: boolean;
  summary: KpiSummary;
  previous: KpiSummary;
  agents: KpiAgent[];
  by_status: Record<Status, number> | null;
  top_repeaters: { number: string; repeats: number }[];
  days: { day: string; calls: number; answered: number; unanswered: number }[];
  followup?: FollowupKpi;
  shares?: ShareKpi;
  agent_score?: AgentScoreKpi;
}

// spec 2026-11-23-agent-kpi: customer-service employee KPI %; scores 0-100 in steps of 10, null = no data
export interface AgentScore {
  answered: number; missed: number; recalled: number; answer_score: number | null;
  forms_due: number; forms_on_time: number; forms_score: number | null;
  // show-only: his tickets (filled forms, not "no follow-up"), closed by him with a solution, sent to a forward person
  // missing in numbers saved (snapshots) before the circles existed
  tickets?: number; solved?: number; forwarded?: number;
  aht: number | null; aht_score: number | null; kpi: number | null;
}
export interface AgentScoreKpi { from: string; to: string; agents: Record<string, AgentScore> }

export interface KpiFilters { from: string; to: string; team: string; agent: string }   // from/to: YYYY-MM-DD, both days included

export interface ArchivedReport {
  id: number;
  period_type: "week" | "month";
  period_start: string;
  period_end: string;
  scope: string;
  size_bytes: number;
  generated_at: string;
}

export interface HealthItem { key: string; state: "ok" | "warn" | "bad" | "off"; [k: string]: unknown }
export interface Health { ok: boolean; problems: string[]; checked_at: string; items: HealthItem[] }

// ---------- call analysis (spec 2026-11-14-call-analysis): admin + supervisor only ----------
export interface AnalysisContent {
  status: "queued" | "running" | "done" | "error" | "skipped";
  model: string;
  prompt_version: string;
  summary?: string;              // plain text: rendered as text, never as HTML
  topic?: string;
  topic_label?: string;
  action_items?: string[];
  escalation?: boolean | null;
  trimmed?: boolean;
}
export interface Estimate { score: number; reason: string; label: string }
export interface CallAnalysis {
  call_id: number;
  analysis: AnalysisContent | null;
  estimate: Estimate | null;
  estimate_hidden: "blind" | "not_frozen" | null;
  flags: { kind: string; phrase: string; start: number; end: number }[];
  // long_s = the "long silence" threshold (seconds) these numbers were computed with (config/rules.yaml)
  silence: { share: number; seconds: number; longest: number; count: number; long_count: number;
             long_s: number | null } | null;
}
export interface RatingProgress {
  labels: number; labels_target: number; blind_frozen: boolean; blind_rated: number; blind_target: number; mine: boolean;
}
export interface RatingItem { call_id: number; start_time: string; talk_seconds: number; blind: boolean }
export interface RatingQueue { progress: RatingProgress; items: RatingItem[] }
export interface RatingCall {
  call_id: number;
  start_time: string;
  talk_seconds: number;
  has_recording: boolean;
  blind: boolean;
  analysis: AnalysisContent | null;   // always null for blind-set calls (no LLM judgement before the rating)
  estimate: Estimate | null;     // always null for blind-set calls
  my_label: { score: number; note: string | null } | null;
  locked: boolean;               // blind-set call already rated by me: the rating is final
}


// Live board (WebSocket /api/live). Caller numbers arrive masked (last 4 digits) from the server.
export interface LiveCall {
  call_id: string;
  state: "waiting" | "ringing" | "talking" | "holding";
  direction: "inbound" | "outbound" | "internal";
  agents: string[];            // extensions talking / holding
  ringing: string[];           // extensions ringing
  caller: string | null;       // masked, e.g. ••••4567
  queue: string | null;
  started_at: number;          // epoch seconds
  answered_at: number | null;
}

export type LiveDelta =
  | { op: "reset" }
  | { op: "remove"; call_id: string }
  | { op: "upsert"; call: LiveCall };

export type LiveMessage =
  | { type: "snapshot"; available: boolean; seq: number | null; status: string; calls: LiveCall[];
      last_seen: number | null; server_time: number }
  | { type: "delta"; seq: number; status: string; deltas: LiveDelta[]; published_at: number };

// ---------- agent + supervisor work (spec 2026-11-15-agent-supervisor) ----------
export type CallbackStatus = "waiting" | "on_time" | "late" | "missed" | "no_number";
export type FormState = "missing" | "overdue" | "on_time" | "late";
export interface FollowupForm {
  no_followup: boolean;
  what_happened: string | null;
  solved: boolean | null;
  priority: "high" | "medium" | "low" | null;   // first form only; null = old form or no follow-up
  priority_ar: string | null;
  responsible_kind: "user" | "customer" | "other_department" | "forward" | null;
  responsible_user_id: number | null;
  forward_person_id?: number | null;   // part 4: the branch supervisor (responsible_kind "forward")
  forward_note?: string | null;
  expected_at: string | null;
  callback_at: string | null;
  first_filled_at: string;
  updated_at: string;
}
export interface Callback { at: string; due: string; status: CallbackStatus; by_ext: string | null; call_id: number | null; time: string | null;
  answered: boolean | null; round: number;   // from the PBX record of the callback call (null = no callback call yet)
  ring_seconds?: number | null; hangup_by?: HangupBy | null; early_tries?: EarlyTries | null }
export interface FollowupItem {
  call_id: number; start_time: string; end_time: string; customer_number: string | null; agent_ext: string | null;
  agent_name: string; talk_seconds: number; deadline: string; form_state: FormState; form: FollowupForm | null;
  callback: Callback | null; came_back: boolean;
  step: Step; round: number; note_deadline: string | null; history: HistoryEntry[];
  solve_by?: string | null;     // not solved without a callback: the expected solve time (max 2 days)
  my_note?: string | null;      // the viewer's own private reminder (only they see it)
  forward?: Forward | null;     // part 4: forwarded to a branch supervisor in the customer-service system
}
export interface Forward {
  person_id: number | null; name: string | null; branch: string | null; ext: string | null; note: string | null;
  status: "pending" | "sent" | "failed" | null; ticket_number: number | null; forwarded_at: string | null;
  error: string | null;
  closed_at?: string | null; solution?: string | null; checked_at?: string | null;   // D2: read back from the ticket
  proof?: ForwardProof | null;
  // the forward chain: employee (1) -> his branch supervisor (2) -> one manager (3), 24 h each
  hops?: ForwardHopView[]; level?: 1 | 2 | 3 | null; holders?: string[]; due_at?: string | null;
  // D3: what we wrote on the ticket, the tracker
  messages?: ForwardMessageView[];
  tracker?: TrackerItem[];
}
export interface ForwardKpiPerson {
  person_id: number; level: 1 | 2 | 3; name: string | null; branch: string | null; received: number; solved: number;
  solved_in_24h: number; decided: number; in_24h_rate: number | null; avg_seconds_to_solve: number | null;
  open: number; late: number;
  mistakes: { call_id: number; sent_at: string | null; due: string | null; ended_at: string | null; reason: string;
    ticket_number: number | null; customer_number: string | null;
    agent: string | null }[];
}
export interface ForwardKpi { from: string; to: string; people: ForwardKpiPerson[] }
export interface ForwardMessageView {
  id: number; kind: "answer" | "note" | "summary" | "seen"; text: string | null;
  status: "pending" | "waiting" | "sent" | "failed" | "done"; error: string | null; at: string | null;
  sent_at: string | null;
}
export interface TrackerItem {
  kind: "step" | "call" | "remark" | "answer" | "note" | "summary" | "seen"; label: string; at: string | null;
  state: "done" | "current" | "late" | "bad" | "future"; detail: string | null;
  status?: ForwardMessageView["status"]; error?: string | null; solution?: string | null;
}
export interface ForwardHopView {
  level: 1 | 2 | 3; name: string | null; branch: string | null; ticket_number: number | null;
  result: "pending" | "open" | "solved" | "passed_on" | "closed_by_other" | "failed";
  sent_at: string | null; closed_at: string | null; ended_at: string | null; error: string | null;
}
// D2: the supervisor's calls to the customer after the forward; the LAST one decides (answered, > 60 s, score > 7)
export interface ForwardProof {
  ok: boolean;
  reason: "no_ext" | "no_call" | "not_answered" | "short" | "waiting_score" | "low_score" | null;
  calls: { call_id: number; time: string; answered: boolean; talk_seconds: number; score: number | null }[];
}
export interface ForwardOption { id: number; name: string; branch: string; ext: string | null;
  supervisor?: boolean; manager?: boolean }
// follow-up stages (spec 2026-11-15-followup-stages)
export type Step = "required" | "overdue" | "no_followup" | "solved_first" | "waiting_callback" | "callback_missed"
  | "note_needed" | "solved_after" | "no_number" | "waiting_solution" | "solution_overdue"
  | "forwarded" | "forward_overdue" | "forward_failed" | "forward_solved" | "forward_unconfirmed";
export interface HistoryEntry {
  round: number; what_happened: string | null; solved: boolean | null; no_followup: boolean;
  priority: "high" | "medium" | "low" | null; priority_ar: string | null;    // round 1 only
  responsible_kind: string | null; responsible_user_id: number | null; responsible: string | null;
  expected_at: string | null; callback_at: string | null; at: string; by: string | null;
  callback_status: CallbackStatus | null;
  callback_call: { call_id: number; time: string; by_ext: string | null; answered: boolean | null;
    ring_seconds?: number; hangup_by?: HangupBy | null; call_answered?: boolean } | null;
  early_tries?: EarlyTries | null;
}
export interface NoteIn {
  round: number; what_happened: string; solved: boolean; responsible_kind?: string;
  responsible_user_id?: number | null; expected_at?: string; callback_at?: string;
}
export interface FollowupCounts { forms: number; notes: number; callbacks_today: number; missed: number;
  no_followup: number; forward_solved_today?: number }   // calls marked "لا تحتاج متابعة" in من/إلى
export interface Person { id: number; username: string; role: string; ext: string | null }
export type FollowupView =
  | { needed: false; enabled: boolean }
  | (FollowupItem & { needed: true; enabled: true; mine?: boolean; can_edit: boolean; lock_reason: string | null; options: Person[];
      forward_enabled?: boolean; forward_options?: ForwardOption[]; training_enabled?: boolean });
// the training look-up (spec "Part 4: the training lookup"): the caller's student record + suggested person
export interface Placement { branch: string; diploma: string; level: string; section: string; status: string;
  trainers: string[] }
export interface StudentLookup {
  enabled: boolean; students: { student: string; placements: Placement[] }[];
  suggestion: { person_id: number; kind: "trainer" | "branch_supervisor"; name: string } | null;
  error: "not_mobile" | "unavailable" | "bad_query" | null;
}
export interface FollowupList { settings: Settings; items: FollowupItem[]; truncated?: boolean; linked: boolean;
  counts: FollowupCounts; older_action: number;    // older_action: work left before من (62-day look-back)
  unsolved: FollowupItem[]; unsolved_truncated?: boolean }   // "تحتاج حل": open problems, whatever من/إلى say
export interface FollowupIn {
  no_followup: boolean; what_happened?: string; solved?: boolean; priority?: string; responsible_kind?: string;
  responsible_user_id?: number | null; expected_at?: string; callback_at?: string;
  forward_person_id?: number | null; forward_note?: string;
}
// spec 2026-11-25-share-chat: a shared call is a chat between the supervisors and one agent
export const OPEN_CHAT = "callsight:open-chat";     // window event: open this chat id in the popup (ChatDock)
export type ChatStatus = "open" | "archived" | "closed";
export interface ChatMessage { id: number; text: string; at: string; who: string; agent: boolean; mine: boolean }
export interface Share {
  id: number; call_id: number; from: string; to: string; to_user_id: number; to_ext: string | null; created_at: string; note: string;
  seen_at: string | null;       // the agent opened the chat the first time
  call_start: string | null; agent_ext: string | null;
  status: ChatStatus; archived_at: string | null; closed_at: string | null;
  first_reply_at: string | null; deadline: string; reply_state: ShareReplyState;   // 24 h to reply (KPI)
  kind: "share" | "ask";        // ask = the agent asked the supervisor on 114 (from = that supervisor); no KPI
  last: { text: string; at: string; who: string; agent: boolean } | null; last_at: string;
  unread: number;               // messages from the other side not read yet
  messages?: ChatMessage[];     // only when one chat is opened
}
export type ShareReplyState = "pending" | "on_time" | "late" | "missing" | "old"   // old = sent before the 24 h rule
  | "ask_waiting" | "ask_answered";      // an agent's question: the agent wrote last / the supervisor answered
export interface ShareList { items: Share[]; truncated: boolean; open: number; unread: number }
export interface ShareFilters { box: "open" | "archive"; agent?: string; from?: string; to?: string }
export interface ShareKpiBucket { due: number; on_time: number; late: number; missing: number; rate: number | null }
export interface ShareKpi { since: string | null; hours: number; summary: ShareKpiBucket; agents: Record<string, ShareKpiBucket> }
export interface CallShares { items: Share[]; targets: { id: number; username: string; ext: string | null }[] }
export interface AgentSummary {
  call_id: number;
  analysis: { status: string; summary?: string; topic_label?: string; action_items?: string[] } | null;
}
export interface Settings { followup_start: string | null; followup_kpi_since: string | null }
export interface AppUserRow {
  id: number; username: string; role: string; ext: string | null; active: boolean; locked: boolean;
  created_at: string | null;
}
// team extensions (spec 2026-12-23-team-editor)
export interface TeamHours { start: string; day_end: string; missed_until: string; form_due: string; days_off: string[] }
export interface TeamRow {
  ext: string; name: string; team: string; page: boolean; joined: string | null; hours: TeamHours | null; today: boolean;
  can_edit: boolean; changed: boolean; hours_since: string | null;
}
export interface TeamPage {
  rows: TeamRow[]; phones: { ext: string; name: string }[]; teams: string[]; hours_team: string;
  synced_at: string | null; loaded_at: string | null;
}
export interface ApiClientRow { id: number; name: string; prefix: string; active: boolean; created_at: string | null; last_used_at: string | null }
export interface AdminLogRow { id: number; user: string; action: string; target: string; reason: string | null; at: string }
// rules page (spec 2026-11-17-rules-editor)
export type RuleListName = "bad_words" | "escalation" | "competitor" | "competitor_own" | "competitor_ignore";
export interface RulesPage {
  can_edit: boolean;
  lists: Record<RuleListName, string[]>;
  topics: [string, string][];
  competitor_word: string | null;
  competitor_label: string | null;
  limits: { items: number; letters: number; topics: number; label: number };
  version: string;
  recheck_days: number;
  recheck_enabled: boolean;
}
export interface RuleChangeRow { id: number; list: string; user: string | null; added: string[]; removed: string[];
  reason: string; at: string }
export interface RuleHit { kind: string; phrase: string }
export interface FollowupKpiBucket {
  forms_due: number; forms_on_time: number; forms_rate: number | null;
  callbacks_due: number; callbacks_on_time: number; callbacks_rate: number | null; came_back: number;
  // follow-up stages
  answered_forms: number; solved_first: number; first_rate: number | null; solved_after: number; open: number;
  rounds_to_solve: number; avg_rounds: number | null; notes_due: number; notes_on_time: number; notes_rate: number | null;
  no_followup: number; no_followup_rate: number | null;   // share of the filled forms (show-only)
}
export interface FollowupKpi {
  enabled: boolean; active: boolean; start: string | null; since: string | null;
  summary: FollowupKpiBucket; agents: Record<string, FollowupKpiBucket>;
}

/** A refused write: `message` is the server's reason (shown to the user). */
export class Refused extends Error {}

async function send<T>(method: string, url: string, body?: unknown): Promise<T> {
  const r = await fetch(url, {
    method,
    credentials: "same-origin",
    headers: body === undefined ? undefined : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (r.status === 401) throw new Unauthorized();
  if (!r.ok) {
    let msg = "";
    try {
      const d = await r.json();
      msg = typeof d.detail === "string" ? d.detail : "";
    } catch { /* not JSON */ }
    throw new Refused(msg || (r.status === 422 ? "بيانات غير صحيحة. راجع الحقول ثم أعد المحاولة." : `HTTP ${r.status}`));
  }
  return r.json() as Promise<T>;
}

export class Unauthorized extends Error {}
export class NotFound extends Error {}
export class BadRequest extends Error {}

async function get<T>(url: string): Promise<T> {
  const r = await fetch(url, { credentials: "same-origin" });
  if (r.status === 401) throw new Unauthorized();
  if (r.status === 404) throw new NotFound();
  if (r.status === 422) throw new BadRequest();
  if (!r.ok) throw new Error(`HTTP ${r.status}`);
  return r.json() as Promise<T>;
}

function kpiQuery(f: KpiFilters): string {
  const p = new URLSearchParams({ date_from: f.from, date_to: f.to });
  if (f.team) p.set("team", f.team);
  if (f.agent) p.set("agent", f.agent);
  return p.toString();
}

function query(f: Filters, extra: Record<string, string> = {}): string {
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries({ ...f, ...extra })) if (v) p.set(k, v);
  return p.toString();
}

export const api = {
  me: () => get<Me>("/api/me"),
  agents: () => get<Agent[]>("/api/agents"),
  /** Live Listen: the PBX rings the supervisor's own extension (spec 2026-11-17-listen). */
  liveListen: (callId: string) => send<{ ok: boolean }>("POST", `/api/live/${encodeURIComponent(callId)}/listen`),
  calls: (f: Filters, page: number) => get<CallPage>(`/api/calls?${query(f, { page: String(page) })}`),
  summary: (f: Filters) => get<Summary>(`/api/calls/summary?${query(f)}`),
  call: (id: number) => get<CallDetail>(`/api/calls/${id}`),
  recordingUrl: (id: number) => `/api/calls/${id}/recording`,
  transcript: (id: number) => get<Transcript>(`/api/calls/${id}/transcript`),
  transcriptTxtUrl: (id: number) => `/api/calls/${id}/transcript.txt`,
  async login(username: string, password: string): Promise<{ ok: true } | { ok: false; message: string }> {
    const r = await fetch("/api/login", {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ username, password }),
    });
    if (r.ok) return { ok: true };
    return { ok: false, message: "اسم المستخدم أو كلمة المرور غير صحيحة، أو الحساب موقوف 15 دقيقة بعد 5 محاولات خاطئة" };
  },
  kpi: (f: KpiFilters) => get<KpiReport>(`/api/kpi?${kpiQuery(f)}`),
  reportPdfUrl: (f: KpiFilters) => `/api/reports/pdf?${kpiQuery(f)}`,
  reports: () => get<ArchivedReport[]>("/api/reports"),
  archivedPdfUrl: (id: number) => `/api/reports/${id}/pdf`,
  health: () => get<Health>("/api/health"),
  goldset: () => get<GoldClip[]>("/api/goldset"),
  goldClip: (id: number) => get<GoldClip>(`/api/goldset/${id}`),
  goldAudioUrl: (id: number) => `/api/goldset/${id}/audio`,
  firstSpeaker: () => get<FirstSpeakerList>("/api/first-speaker"),
  saveFirstSpeaker: (id: number, who: "agent" | "customer" | "skip" | null) =>
    send<{ id: number; first_speaker: "agent" | "customer" | "skip" | null }>("PUT", `/api/first-speaker/${id}`, { who }),
  async saveGoldText(id: number, text: string): Promise<GoldClip> {
    const r = await fetch(`/api/goldset/${id}`, {
      method: "PUT",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text }),
    });
    if (r.status === 401) throw new Unauthorized();
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    return r.json() as Promise<GoldClip>;
  },
  logout: () => fetch("/api/logout", { method: "POST", credentials: "same-origin" }),
  forwards: (p: { from?: string; to?: string; state?: string; level?: string; branch?: string; person?: string;
    need?: string }) => {
    const q = new URLSearchParams();
    for (const [k, v] of Object.entries(p)) if (v) q.set(k, v);
    return get<ForwardsList>(`/api/forwards?${q.toString()}`);
  },
  forwardStory: (id: number) => get<ForwardStory>(`/api/forwards/${id}`),
  // a supervisor closes the forwarded problem: this person solved it (KPI point), the ticket closes there
  forwardDecide: (id: number, hopId: number) =>
    send<ForwardStory>("POST", `/api/forwards/${id}/decide`, { hop_id: hopId }),
  // our worker could not close the ticket there; staff closed it by hand and say so (leaves "needs action now")
  forwardClosedByHand: (id: number, hopId: number) =>
    send<ForwardStory>("POST", `/api/forwards/${id}/closed-by-hand`, { hop_id: hopId }),
  // D4 (req 20): the people problems were forwarded to (staff only)
  forwardKpi: (p: { from: string; to: string }) => {
    const q = new URLSearchParams();
    if (p.from) q.set("from", p.from);
    if (p.to) q.set("to", p.to);
    return get<ForwardKpi>(`/api/kpi/forwards?${q.toString()}`);
  },
  followup: (id: number) => get<FollowupView>(`/api/calls/${id}/followup`),
  student: (id: number) => get<StudentLookup>(`/api/calls/${id}/student`),
  // the agent's typed ID / phone goes in the body, never the URL (access logs keep URLs)
  studentSearch: (id: number, q: string) => send<StudentLookup>("POST", `/api/calls/${id}/student`, { q }),
  saveFollowup: (id: number, body: FollowupIn) => send<FollowupView>("PUT", `/api/calls/${id}/followup`, body),
  myNote: (id: number, text: string) => send<{ call_id: number; text: string | null }>("PUT", `/api/calls/${id}/my-note`, { text }),
  addNote: (id: number, body: NoteIn) => send<FollowupView>("POST", `/api/calls/${id}/followup/notes`, body),
  followups: (p: { from?: string; to?: string; agent?: string; state?: string; priority?: string }) => {
    const q = new URLSearchParams();
    for (const [k, v] of Object.entries(p)) if (v) q.set(k, v);
    return get<FollowupList>(`/api/followups?${q.toString()}`);
  },
  agentSummary: (id: number) => get<AgentSummary>(`/api/calls/${id}/summary`),
  chats: (f: ShareFilters) => {
    const q = new URLSearchParams({ box: f.box });
    if (f.agent) q.set("agent", f.agent);
    if (f.box === "archive" && f.from) q.set("from", f.from);
    if (f.box === "archive" && f.to) q.set("to", f.to);
    return get<ShareList>(`/api/chats?${q}`);
  },
  chat: (id: number) => get<Share>(`/api/chats/${id}`),       // also marks it read
  chatSay: (id: number, text: string) => send<Share>("POST", `/api/chats/${id}/messages`, { text }),
  chatState: (id: number, action: "archive" | "close" | "reopen") => send<Share>("POST", `/api/chats/${id}/${action}`),
  callShares: (id: number) => get<CallShares>(`/api/calls/${id}/shares`),
  share: (id: number, to_user_id: number, note: string) =>
    send<Share>("POST", `/api/calls/${id}/shares`, { to_user_id, note }),
  unshare: (id: number) => send<{ ok: true }>("DELETE", `/api/shares/${id}`),
  ask: (id: number, text: string) => send<Share>("POST", `/api/calls/${id}/ask`, { text }),   // agent -> supervisor 114
  users: () => get<AppUserRow[]>("/api/admin/users"),
  createUser: (username: string, role: string, ext: string | null) =>
    send<AppUserRow & { password: string }>("POST", "/api/admin/users", { username, role, ext }),
  changeUser: (id: number, patch: { role?: string; ext?: string; clear_ext?: boolean; active?: boolean }) =>
    send<AppUserRow>("PATCH", `/api/admin/users/${id}`, patch),
  resetPassword: (id: number) => send<{ id: number; username: string; password: string }>("POST", `/api/admin/users/${id}/password`),
  team: () => get<TeamPage>("/api/admin/team"),
  addTeamExt: (ext: string, team: string, hours: TeamHours | null) =>
    send<{ ext: string; loading: boolean }>("POST", "/api/admin/team", { ext, team, hours }),
  saveTeamHours: (ext: string, hours: TeamHours) => send<{ ext: string }>("PUT", `/api/admin/team/${ext}/hours`, hours),
  undoTeamExt: (ext: string) => send<{ ok: true }>("DELETE", `/api/admin/team/${ext}`),
  loadTeamToday: (ext: string) => send<{ ok: true }>("POST", `/api/admin/team/${ext}/load`),
  refreshPhones: () => send<{ ok: true }>("POST", "/api/admin/team/refresh"),
  settings: () => get<Settings>("/api/admin/settings"),
  saveSettings: (s: Settings) => send<Settings>("PUT", "/api/admin/settings", s),
  adminLog: () => get<AdminLogRow[]>("/api/admin/log"),
  apiClients: () => get<ApiClientRow[]>("/api/admin/api-clients"),
  createApiClient: (name: string) => send<ApiClientRow & { key: string }>("POST", "/api/admin/api-clients", { name }),
  disableApiClient: (id: number) => send<ApiClientRow>("POST", `/api/admin/api-clients/${id}/disable`),
  rules: () => get<RulesPage>("/api/rules"),
  rulesHistory: () => get<RuleChangeRow[]>("/api/rules/history"),
  changeRuleList: (name: RuleListName, add: string[], remove: string[], reason: string) =>
    send<{ name: string; items: string[] }>("POST", `/api/rules/lists/${name}`, { add, remove, reason }),
  changeTopics: (set: Record<string, string>, remove: string[], reason: string) =>
    send<{ name: string; items: [string, string][] }>("POST", "/api/rules/topics", { set, remove, reason }),
  testSentence: (text: string) => send<{ hits: RuleHit[] }>("POST", "/api/rules/test", { text }),
  rulesRecheck: () => send<{ queued: boolean; days: number }>("POST", "/api/rules/recheck"),
  deleteContent: (id: number, reason: string, confirm: number) =>
    send<{ ok: true; deleted: string[] }>("POST", `/api/calls/${id}/delete-content`, { reason, confirm }),
  analysis: (id: number) => get<CallAnalysis>(`/api/calls/${id}/analysis`),
  ratingQueue: () => get<RatingQueue>("/api/rating/queue"),
  ratingCall: (id: number) => get<RatingCall>(`/api/rating/calls/${id}`),
  // prefillShown = the LLM estimate the page displayed when the rating was given (the server checks it)
  async saveRating(id: number, score: number, note: string, prefillShown: number | null): Promise<void> {
    const r = await fetch(`/api/rating/calls/${id}`, {
      method: "PUT",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ score, note: note.trim() || null, prefill_shown: prefillShown }),
    });
    if (r.status === 401) throw new Unauthorized();
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
  },
};

// ---------- the forwards page (staff): archive, story, numbers ----------
export type ForwardState = "open" | "solved" | "unsolved" | "send_failed" | "sending";
// "needs action now": late / due within 4 h / send failed or stuck (or the chain stopped) / ticket close failed
// there / open + high
export type ForwardNeed = "late" | "soon" | "send" | "erp_close" | "high";
export interface ForwardLineItem {
  call_id: number; customer_number: string | null; agent_ext: string | null; agent_name: string;
  priority: string | null; ticket_number: number | null; forwarded_at: string | null; state: ForwardState;
  level: 1 | 2 | 3 | null; first: { name: string | null; branch: string | null }; holders: string[];
  solved_by: { name: string | null; level: number } | null; solved_at: string | null; seconds_to_solve: number | null;
  saved_at: string | null; send_error: string | null;
  due: string | null;          // the holders' 24 h ends (open only)
  chain: ForwardChainStep[];   // who held it, one step per level in order
  needs: ForwardNeed[]; repeat: number;   // repeat = other forwards of this customer in the 30 days before
  waiting_check: boolean;      // a branch supervisor closed it; our check of his call to the customer is due
  hop_error: string | null;    // why the holder's step is stuck (e.g. nobody linked to pass it to)
}
export interface ForwardChainStep {
  level: 1 | 2 | 3; names: string[]; result: string;
  now: boolean;                // it is with this step now (open problem)
  sent_at: string | null; due: string | null;   // due: this step's 24 h end (now only)
  seconds: number | null;      // how long it stayed with this step (ended steps)
}
export interface ForwardPersonStats {
  person_id: number; name: string | null; branch: string | null; received: number; solved: number;
  not_solved_24h: number; closed_no_good_call: number; closed_by_other: number; open: number;
  avg_seconds_to_solve: number | null;
}
export interface ForwardInsights {
  totals: { forwarded: number; open: number; unsolved: number; solved_1: number; solved_2: number; solved_3: number;
    avg_seconds_to_solve: number | null };
  employees: ForwardPersonStats[]; supervisors: ForwardPersonStats[]; managers: ForwardPersonStats[];
  branches: { branch: string; received: number; solved_in_branch: number; went_to_managers: number }[];
}
export interface ForwardsList {
  items: ForwardLineItem[]; truncated: boolean; insights: ForwardInsights; from: string; to: string;
  attention: Record<ForwardNeed, number>;
  filters: { branches: string[]; people: { id: number; name: string; branch: string }[] };
}
export interface ForwardStoryHop {
  hop_id: number; level: 1 | 2 | 3; name: string | null; branch: string | null; ticket_number: number | null;
  result: "pending" | "open" | "solved" | "passed_on" | "closed_by_other" | "failed";
  sent_at: string | null; closed_at: string | null; ended_at: string | null; solution: string | null;
  error: string | null;
  items: { kind: string; type: string; note: string | null; at: string | null; actor: string | null }[];
  items_cut: boolean;
  calls: ForwardProof["calls"] | null; proof: ForwardProof | null;
  // our supervisor's close (2026-11-22): who decided this person solved it; the ticket's close there
  decided_by: string | null; decided_at: string | null; erp_close: "pending" | "done" | "failed" | "manual" | null;
  can_decide: boolean;
}
export interface ForwardStory {
  call_id: number; customer_number: string | null; priority: string | null; state: ForwardState;
  agent: { ext: string | null; name: string; what_happened: string | null; note: string | null;
    forwarded_at: string | null; ticket_number: number | null; call_time: string | null };
  hops: ForwardStoryHop[];
  other_items?: ForwardStoryHop["items"];     // read before the chain, outside every person's time
}
