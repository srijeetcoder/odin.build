export interface OdinClientOptions {
  /** Odin API key (odin api-key create). Defaults to process.env.ODIN_API_KEY. */
  apiKey?: string;
  /** Base URL for the ask() helper. Defaults to ODIN_BASE_URL or http://127.0.0.1:8765. */
  baseUrl?: string;
  /** Request timeout in milliseconds (default 120000). */
  timeoutMs?: number;
}

export interface HistoryTurn {
  question: string;
  answer: string;
}

export interface AskOptions {
  /** Earlier turns, so short follow-ups keep the previous entity. */
  history?: HistoryTurn[];
  /** Force web search on/off for this question. */
  web?: boolean;
  /** Show citations/sources. Default false: clean purified answer only. */
  showSources?: boolean;
}

export interface ChatMessage {
  role: "system" | "user" | "assistant";
  content: string;
}

export class OdinClient {
  constructor(baseUrl?: string, options?: OdinClientOptions);
  readonly baseUrl: string;
  /** Ask your local AI one question. Returns the answer text. */
  ask(question: string, options?: AskOptions): Promise<string>;
  /** OpenAI-style chat completion. Returns the reply text. */
  chat(messages: ChatMessage[], model?: string): Promise<string>;
  health(): Promise<Record<string, unknown>>;
  models(): Promise<Record<string, unknown>>;
}

/** Ask with defaults from ODIN_BASE_URL / ODIN_API_KEY. */
export function ask(question: string, options?: OdinClientOptions & AskOptions): Promise<string>;

export const version: string;
